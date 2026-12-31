// Llama 2 inference in 8-bit integers, for a microcontroller with no memory to spare.
//
// The weights stay in flash. RAM holds one token's working values plus the
// attention cache, also in 8 bits, which is by far the biggest part (about 180 KB).
// Written for the models in karpathy/tinyllamas; the maths follows karpathy/llama2.c.
#include "engine.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#if defined(__ARM_FEATURE_DSP) && __ARM_FEATURE_DSP
#include <arm_acle.h>
#define USE_DSP 1
#endif

enum {
    DIM = 64, HIDDEN = 172, LAYERS = 5, HEADS = 8, KV_HEADS = 4, VOCAB = 512, CONTEXT = 512,
    HEAD = DIM / HEADS, KV_DIM = HEAD * KV_HEADS,
};
// Tokens 3 to 258 are raw bytes, for characters the vocabulary proper lacks. The model
// hardly saw them in training, so ordinary letters must not be read as these.
enum { BOS = 1, EOS = 2, FIRST_BYTE = 3, FIRST_PIECE = 259 };
#define TOP_P 0.9f

#include "layout.h"

typedef struct {
    const float *scale;  // one per row
    const int8_t *w;
} matrix;

typedef struct {
    const float *norm_att, *norm_ffn;
    matrix q, k, v, o, w1, w2, w3;
} layer;

static matrix emb;
static const float *norm_out;
static layer layers[LAYERS];
static const float *merge_score;
static const uint16_t *piece_at;
static const char *pieces;

static int8_t key_cache[LAYERS][CONTEXT][KV_DIM], value_cache[LAYERS][CONTEXT][KV_DIM];
static float key_scale[LAYERS][CONTEXT], value_scale[LAYERS][CONTEXT];

static float x[DIM], scores[VOCAB];
static float rot_cos[HEAD / 2], rot_sin[HEAD / 2];
static uint16_t prompt[CONTEXT];
static int prompt_len, pos, phase, token, ended = 1;
static float heat;
static uint32_t rng;
static const char *text;
static size_t text_len;

static float neurons[HIDDEN];
static int scanned;  // the layer they belong to
static float odds[VOCAB];  // the chance each token had of being picked
static int chose;  // whether the latest token was a choice at all
static struct { int token; float chance; } rivals[LLM_RIVALS];
static struct { int active, first, begun, token, pos; float chance; } aside;

// The file: "LLM1", seven sizes, the embedding, the final norm, then for each layer
// its two norms and seven matrices, then the vocabulary. A matrix is a float scale
// per row followed by its int8 weights.

static const uint8_t *cursor;

static const void *take(size_t bytes) {
    const uint8_t *p = cursor;
    cursor += bytes;
    return p;
}

static matrix take_matrix(int rows, int cols) {
    matrix m;
    m.scale = take(rows * sizeof(float));
    m.w = take(rows * cols);
    return m;
}

int llm_load(const void *model) {
    static const int32_t expected[] = {DIM, HIDDEN, LAYERS, HEADS, KV_HEADS, VOCAB, CONTEXT};
    ended = 1;
    cursor = model;
    if (memcmp(take(4), "LLM1", 4) || memcmp(take(sizeof expected), expected, sizeof expected)) {
        return -1;
    }
    emb = take_matrix(VOCAB, DIM);
    norm_out = take(DIM * sizeof(float));
    for (layer *l = layers; l < layers + LAYERS; l++) {
        l->norm_att = take(DIM * sizeof(float));
        l->norm_ffn = take(DIM * sizeof(float));
        l->q = take_matrix(DIM, DIM);
        l->k = take_matrix(KV_DIM, DIM);
        l->v = take_matrix(KV_DIM, DIM);
        l->o = take_matrix(DIM, DIM);
        l->w1 = take_matrix(HIDDEN, DIM);
        l->w2 = take_matrix(DIM, HIDDEN);
        l->w3 = take_matrix(HIDDEN, DIM);
    }
    merge_score = take(VOCAB * sizeof(float));
    piece_at = take((VOCAB + 1) * sizeof(uint16_t));
    pieces = (const char *)cursor;
    return 0;
}

// Arithmetic

static float quantise(int8_t *out, const float *in, int n) {
    float most = 0;
    for (int i = 0; i < n; i++) {
        float a = fabsf(in[i]);
        if (a > most) {
            most = a;
        }
    }
    if (most == 0) {
        memset(out, 0, n);
        return 0;
    }
    float k = 127 / most;
    for (int i = 0; i < n; i++) {
        float v = in[i] * k;
        out[i] = (int8_t)(v < 0 ? v - 0.5f : v + 0.5f);
    }
    return most / 127;
}

// out = m * in. `cols` is a multiple of 4.
static void multiply(float *out, matrix m, const float *in, int rows, int cols) {
    int8_t q[HIDDEN] __attribute__((aligned(4)));
    float scale = quantise(q, in, cols);
    const int8_t *w = m.w;
#if USE_DSP
    // Each 32-bit word of weights meets two pairs of 16-bit inputs, bytes 0 and 2 then
    // 1 and 3, which is the order SXTB16 unpacks them in.
    uint32_t pairs[HIDDEN / 2];
    for (int i = 0; i < cols; i += 4) {
        uint32_t four;
        memcpy(&four, q + i, 4);
        pairs[i / 2] = __sxtb16(four);
        pairs[i / 2 + 1] = __sxtb16(four >> 8 | four << 24);
    }
    for (int r = 0; r < rows; r++) {
        int32_t sum = 0;
        const uint32_t *p = pairs, *end = pairs + cols / 2;
        while (p < end) {
            uint32_t four;
            memcpy(&four, w, 4);
            w += 4;
            sum = __smlad(__sxtb16(four), p[0], sum);
            sum = __smlad(__sxtb16(four >> 8 | four << 24), p[1], sum);
            p += 2;
        }
        out[r] = sum * (m.scale[r] * scale);
    }
#else
    for (int r = 0; r < rows; r++) {
        int32_t sum = 0;
        for (int c = 0; c < cols; c++) {
            sum += w[c] * q[c];
        }
        w += cols;
        out[r] = sum * (m.scale[r] * scale);
    }
#endif
}

static void normalise(float *out, const float *in, const float *gain) {
    float sum = 0;
    for (int i = 0; i < DIM; i++) {
        sum += in[i] * in[i];
    }
    float k = 1 / sqrtf(sum / DIM + 1e-5f);
    for (int i = 0; i < DIM; i++) {
        out[i] = in[i] * gain[i] * k;
    }
}

static void softmax(float *v, int n) {
    float most = v[0], sum = 0;
    for (int i = 1; i < n; i++) {
        if (v[i] > most) {
            most = v[i];
        }
    }
    for (int i = 0; i < n; i++) {
        v[i] = expf(v[i] - most);
        sum += v[i];
    }
    for (int i = 0; i < n; i++) {
        v[i] /= sum;
    }
}

// Mark the position by rotating each pair of values, at a different speed for each pair.
static void rotate(float *v, int n) {
    for (int i = 0; i < n; i += 2) {
        float c = rot_cos[i % HEAD / 2], s = rot_sin[i % HEAD / 2];
        float a = v[i], b = v[i + 1];
        v[i] = a * c - b * s;
        v[i + 1] = a * s + b * c;
    }
}

static void attention(int n) {
    const layer *l = &layers[n];
    float in[DIM], q[DIM], kv[KV_DIM], out[DIM] = {0};
    static float weight[CONTEXT];

    normalise(in, x, l->norm_att);
    multiply(q, l->q, in, DIM, DIM);
    rotate(q, DIM);
    multiply(kv, l->k, in, KV_DIM, DIM);
    rotate(kv, KV_DIM);
    key_scale[n][pos] = quantise(key_cache[n][pos], kv, KV_DIM);
    multiply(kv, l->v, in, KV_DIM, DIM);
    value_scale[n][pos] = quantise(value_cache[n][pos], kv, KV_DIM);

    for (int h = 0; h < HEADS; h++) {
        int at = h / (HEADS / KV_HEADS) * HEAD;
        int8_t want[HEAD];
        float scale = quantise(want, q + h * HEAD, HEAD) / sqrtf(HEAD);
        for (int t = 0; t <= pos; t++) {
            const int8_t *key = key_cache[n][t] + at;
            int32_t sum = 0;
            for (int i = 0; i < HEAD; i++) {
                sum += want[i] * key[i];
            }
            weight[t] = sum * (scale * key_scale[n][t]);
        }
        softmax(weight, pos + 1);
        float *o = out + h * HEAD;
        for (int t = 0; t <= pos; t++) {
            float k = weight[t] * value_scale[n][t];
            const int8_t *value = value_cache[n][t] + at;
            for (int i = 0; i < HEAD; i++) {
                o[i] += k * value[i];
            }
        }
    }
    multiply(in, l->o, out, DIM, DIM);
    for (int i = 0; i < DIM; i++) {
        x[i] += in[i];
    }
}

static void feed_forward(int n) {
    const layer *l = &layers[n];
    float in[DIM], a[HIDDEN], b[HIDDEN];
    normalise(in, x, l->norm_ffn);
    multiply(a, l->w1, in, HIDDEN, DIM);
    multiply(b, l->w3, in, HIDDEN, DIM);
    for (int i = 0; i < HIDDEN; i++) {
        a[i] *= b[i] / (1 + expf(-a[i]));
    }
    memcpy(neurons, a, sizeof neurons);
    scanned = n;
    multiply(in, l->w2, a, DIM, HIDDEN);
    for (int i = 0; i < DIM; i++) {
        x[i] += in[i];
    }
}

// Choosing the next token

static float chance(void) {
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return (rng >> 8) / 16777216.0f;
}

static int likeliest(const float *v) {
    int best = 0;
    for (int i = 1; i < VOCAB; i++) {
        if (v[i] > v[best]) {
            best = i;
        }
    }
    return best;
}

static void work_out_odds(void) {
    for (int i = 0; i < VOCAB; i++) {
        odds[i] = heat > 0 ? scores[i] / heat : scores[i];
    }
    softmax(odds, VOCAB);
}

static int pick(void) {
    if (heat <= 0) {
        return likeliest(scores);
    }
    static float p[VOCAB];
    memcpy(p, odds, sizeof p);
    // Pick from the likeliest tokens that together cover TOP_P. A low `goal` is met by
    // the first few, so there is rarely much searching to do.
    float goal = chance() * TOP_P, sum = 0;
    for (;;) {
        int best = likeliest(p);
        sum += p[best];
        if (sum > goal || p[best] <= 0) {
            return best;
        }
        p[best] = -1;
    }
}

// Turning text into tokens

static int find_piece(const char *a, size_t a_len, const char *b, size_t b_len) {
    for (int i = FIRST_PIECE; i < VOCAB; i++) {
        const char *p = pieces + piece_at[i];
        if ((size_t)(piece_at[i + 1] - piece_at[i]) == a_len + b_len
            && !memcmp(p, a, a_len) && !memcmp(p + a_len, b, b_len)) {
            return i;
        }
    }
    return -1;
}

static void set_prompt(const char *s, size_t len) {
    prompt_len = 0;
    if (!len) {
        return;
    }
    if (len > CONTEXT / 2) {
        len = CONTEXT / 2;
    }
    prompt[prompt_len++] = find_piece(" ", 1, "", 0);
    for (size_t i = 0; i < len; i++) {
        int id = find_piece(s + i, 1, "", 0);
        prompt[prompt_len++] = id < 0 ? FIRST_BYTE + (uint8_t)s[i] : id;
    }
    // Keep joining the best-scoring pair of neighbours until nothing joins.
    for (;;) {
        int best = -1, at = 0;
        for (int i = 0; i + 1 < prompt_len; i++) {
            int a = prompt[i], b = prompt[i + 1];
            int id = find_piece(pieces + piece_at[a], piece_at[a + 1] - piece_at[a],
                pieces + piece_at[b], piece_at[b + 1] - piece_at[b]);
            if (id >= 0 && (best < 0 || merge_score[id] > merge_score[best])) {
                best = id;
                at = i;
            }
        }
        if (best < 0) {
            return;
        }
        prompt[at] = best;
        prompt_len--;
        memmove(prompt + at + 1, prompt + at + 2, (prompt_len - at - 1) * sizeof *prompt);
    }
}

// Running

void llm_start(const char *s, size_t len, float temperature, uint32_t seed) {
    ended = !pieces;
    if (ended) {
        return;
    }
    set_prompt(s, len);
    heat = temperature;
    rng = seed ? seed : 1;
    token = BOS;
    pos = phase = 0;
    text_len = 0;
    chose = aside.active = 0;
    memset(neurons, 0, sizeof neurons);
    scanned = 0;
}

static int is_letter(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '\'';
}

static void set_text(int id) {
    text = pieces + piece_at[id];
    text_len = piece_at[id + 1] - piece_at[id];
}

// One token of a word that wasn't chosen. It uses the cache beyond the real story,
// which the story writes over when it gets there.
static int step_aside(void) {
    int next = aside.first;
    if (next >= 0) {
        aside.first = -1;
    } else {
        work_out_odds();
        next = likeliest(odds);
        pos++;
        char c = pieces[piece_at[next]];
        if ((aside.begun && !is_letter(c)) || next < FIRST_BYTE || pos >= CONTEXT - 1) {
            aside.active = 0;
            token = aside.token;
            pos = aside.pos;
            return LLM_END;
        }
        aside.chance *= odds[next];
    }
    set_text(next);
    char last = text[text_len - 1];
    aside.begun |= last > ' ';
    token = next;
    return LLM_TEXT;
}

int llm_step(void) {
    if (ended) {
        return LLM_END;
    }
    if (aside.active && aside.first >= 0) {
        return step_aside();
    }
    if (phase == 0) {
        for (int i = 0; i < DIM; i++) {
            x[i] = emb.w[token * DIM + i] * emb.scale[token];
        }
        for (int i = 0; i < HEAD / 2; i++) {
            float angle = pos * powf(10000, -2.0f * i / HEAD);
            rot_cos[i] = cosf(angle);
            rot_sin[i] = sinf(angle);
        }
    }
    if (phase < LAYERS) {
        attention(phase);
        feed_forward(phase);
        phase++;
        return LLM_THINKING;
    }
    phase = 0;

    int next;
    chose = aside.active || pos >= prompt_len;
    if (chose) {
        float out[DIM];
        normalise(out, x, norm_out);
        multiply(scores, emb, out, VOCAB, DIM);
        if (aside.active) {
            return step_aside();
        }
        work_out_odds();
        next = pick();
    } else {
        next = prompt[pos];
    }
    pos++;
    ended = next == BOS || next == EOS || pos == CONTEXT;
    if (ended) {
        return LLM_END;
    }
    set_text(next);
    if (token == BOS && text_len && *text == ' ') {
        text++;
        text_len--;
    }
    token = next;
    return LLM_TEXT;
}

const char *llm_text(size_t *len) {
    *len = text_len;
    return text;
}

int llm_position(void) {
    return pos;
}

void llm_scan(uint8_t *levels) {
    enum { WIDTH = 22, HEIGHT = LLM_DOTS / WIDTH };
    float strength[LLM_DOTS], dot[LLM_DOTS], sum = 0, most = 0;
    for (int i = 0; i < HIDDEN; i++) {
        sum += neurons[i] * neurons[i];
    }
    float limit = 2.5f * sqrtf(sum / HIDDEN);  // so that one loud neuron can't drown the rest
    for (int i = 0; i < LLM_DOTS; i++) {
        float a = fabsf(neurons[layout[scanned][i]]);
        strength[i] = a < limit ? a : limit;
    }
    sum = 0;
    for (int i = 0; i < LLM_DOTS; i++) {
        float total = 0, weight = 0;
        for (int dy = -1; dy <= 1; dy++) {
            for (int dx = -1; dx <= 1; dx++) {
                int y = i / WIDTH + dy, x = i % WIDTH + dx;
                if (y >= 0 && y < HEIGHT && x >= 0 && x < WIDTH) {
                    float w = (2 - abs(dy)) * (2 - abs(dx));
                    total += w * strength[y * WIDTH + x];
                    weight += w;
                }
            }
        }
        dot[i] = total / weight;
        sum += dot[i];
        if (dot[i] > most) {
            most = dot[i];
        }
    }
    float mean = sum / LLM_DOTS;  // the quieter half stays dark
    for (int i = 0; i < LLM_DOTS; i++) {
        float v = most > mean ? (dot[i] - mean) / (most - mean) * 7 + 0.5f : 0;
        levels[i] = v > 0 ? (uint8_t)v : 0;
    }
}

float llm_odds(void) {
    return chose ? odds[token] : 1;
}

int llm_rivals(float least) {
    int n = 0;
    while (chose && !ended && !aside.active && n < LLM_RIVALS) {
        int best = -1;
        for (int i = FIRST_BYTE; i < VOCAB; i++) {
            int taken = i == token;
            for (int j = 0; j < n; j++) {
                taken |= i == rivals[j].token;
            }
            if (!taken && odds[i] >= least && (best < 0 || odds[i] > odds[best])) {
                best = i;
            }
        }
        if (best < 0) {
            break;
        }
        rivals[n].token = best;
        rivals[n++].chance = odds[best];
    }
    return n;
}

void llm_consider(int n) {
    if (ended || aside.active || phase) {
        return;
    }
    aside.active = 1;
    aside.begun = 0;
    aside.token = token;
    aside.pos = pos;
    aside.first = rivals[n].token;
    aside.chance = rivals[n].chance;
}

float llm_chance(void) {
    return aside.chance;
}

const float *llm_scores(void) {
    return scores;
}

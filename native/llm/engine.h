// A tiny Llama 2 model that writes stories, one small slice of work at a time.
#pragma once
#include <stddef.h>
#include <stdint.h>

enum { LLM_THINKING, LLM_TEXT, LLM_END };

// Use a file made by tools/llm/convert.py. It is read in place, so it must stay put
// and be 4-byte aligned. Returns 0, or -1 if this build can't run it.
int llm_load(const void *model);

// Begin a story. The prompt is written out first, as part of the story.
void llm_start(const char *prompt, size_t len, float temperature, uint32_t seed);

// Do about a sixth of a token's work. LLM_TEXT means llm_text holds the next few
// letters; LLM_END means the story is over.
int llm_step(void);

const char *llm_text(size_t *len);

// How many tokens of this story have been read or written, including the prompt.
int llm_position(void);

// Looking inside

// A picture of the layer that just ran, like a brain scan: 7 rows of 22 dots, each 0 to 7.
// A dot is a neuron blended with its neighbours. 154 of the layer's 172 are shown, laid
// out so that those which tend to fire together sit together.
#define LLM_DOTS 154
void llm_scan(uint8_t *levels);

// How likely the latest piece was to be picked. 1 if it came from the prompt.
float llm_odds(void);

// The word pieces that came closest to being chosen instead of the latest one, likeliest
// first, leaving out any below `least`. Call straight after LLM_TEXT. Returns how many
// there are, up to LLM_RIVALS; none if the piece came from the prompt.
#define LLM_RIVALS 3
int llm_rivals(float least);

// Follow rival `n` to the end of its word: llm_step then returns that word's pieces, and
// LLM_END when it is done, after which the real story carries on as if nothing happened.
void llm_consider(int n);

// How likely the word being considered was, as far as it has got.
float llm_chance(void);

// The next-token scores behind the latest text, for tests.
const float *llm_scores(void);

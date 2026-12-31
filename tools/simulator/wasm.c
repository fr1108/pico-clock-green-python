// The same engine for the browser simulator, which copies the model into `file`.
#include "engine.h"

#define EXPORT(name) __attribute__((export_name(#name)))

static char file[300 * 1024] __attribute__((aligned(4)));
static char prompt[200];

EXPORT(file) char *get_file(void) { return file; }
EXPORT(prompt) char *get_prompt(void) { return prompt; }
EXPORT(load) int load(void) { return llm_load(file); }
EXPORT(start) void start(int len, float temperature, int seed) { llm_start(prompt, len, temperature, seed); }
EXPORT(step) int step(void) { return llm_step(); }
EXPORT(scan) const uint8_t *scan(void) { static uint8_t out[LLM_DOTS]; llm_scan(out); return out; }
EXPORT(odds) float odds(void) { return llm_odds(); }
EXPORT(rivals) int rivals(float least) { return llm_rivals(least); }
EXPORT(consider) void consider(int n) { llm_consider(n); }
EXPORT(chance) float chance(void) { return llm_chance(); }
EXPORT(text) const char *get_text(void) { size_t n; return llm_text(&n); }
EXPORT(length) int length(void) { size_t n; llm_text(&n); return n; }

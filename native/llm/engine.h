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

// The next-token scores behind the latest text, for tests.
const float *llm_scores(void);

LLM_DIR := $(USERMOD_DIR)
SRC_USERMOD_C += $(LLM_DIR)/engine.c $(LLM_DIR)/modllm.c
CFLAGS_USERMOD += -I$(LLM_DIR) -DLLM_MODEL_PATH=\"$(LLM_DIR)/model.bin\"

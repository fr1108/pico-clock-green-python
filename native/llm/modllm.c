// `import llm`: the story model, as a MicroPython module.
//
//     llm.start(prompt, temperature, seed)
//     llm.step()  -> None while thinking, then bytes of text, then False at the end
//
// and to look inside, as engine.h explains:
//
//     llm.scan()         -> a picture of the last layer: 7 rows of 22 levels, 0 to 7
//     llm.odds()         -> how likely the latest text was, 0 to 1
//     llm.rivals(least)  -> how many other pieces came close to being chosen
//     llm.consider(n)       then step() until False for the word it would have made
//     llm.chance()       -> how likely that word was, 0 to 1
#include "engine.h"
#include "py/runtime.h"

__asm__(
    ".section .rodata.llm_model, \"a\"\n"
    ".balign 4\n"
    ".global llm_model\n"
    "llm_model: .incbin \"" LLM_MODEL_PATH "\"\n"
    ".previous\n");
extern const char llm_model[];

static mp_obj_t start(mp_obj_t prompt, mp_obj_t temperature, mp_obj_t seed) {
    static bool loaded;
    if (!loaded) {
        if (llm_load(llm_model)) {
            mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("model doesn't fit the engine"));
        }
        loaded = true;
    }
    size_t len;
    const char *text = mp_obj_str_get_data(prompt, &len);
    llm_start(text, len, mp_obj_get_float_to_f(temperature), mp_obj_get_int_truncated(seed));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(start_obj, start);

static mp_obj_t step(void) {
    switch (llm_step()) {
        case LLM_THINKING:
            return mp_const_none;
        case LLM_TEXT: {
            size_t len;
            const char *text = llm_text(&len);
            return mp_obj_new_bytes((const byte *)text, len);
        }
        default:
            return mp_const_false;
    }
}
static MP_DEFINE_CONST_FUN_OBJ_0(step_obj, step);

static mp_obj_t scan(void) {
    vstr_t out;
    vstr_init_len(&out, LLM_DOTS);
    llm_scan((uint8_t *)out.buf);
    return mp_obj_new_bytes_from_vstr(&out);
}
static MP_DEFINE_CONST_FUN_OBJ_0(scan_obj, scan);

static mp_obj_t odds(void) {
    return mp_obj_new_float_from_f(llm_odds());
}
static MP_DEFINE_CONST_FUN_OBJ_0(odds_obj, odds);

static mp_obj_t rivals(mp_obj_t least) {
    return MP_OBJ_NEW_SMALL_INT(llm_rivals(mp_obj_get_float_to_f(least)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(rivals_obj, rivals);

static mp_obj_t consider(mp_obj_t n) {
    mp_int_t i = mp_obj_get_int(n);
    if (i < 0 || i >= LLM_RIVALS) {
        mp_raise_ValueError(NULL);
    }
    llm_consider(i);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(consider_obj, consider);

static mp_obj_t chance(void) {
    return mp_obj_new_float_from_f(llm_chance());
}
static MP_DEFINE_CONST_FUN_OBJ_0(chance_obj, chance);

static const mp_rom_map_elem_t globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_llm) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&start_obj) },
    { MP_ROM_QSTR(MP_QSTR_step), MP_ROM_PTR(&step_obj) },
    { MP_ROM_QSTR(MP_QSTR_scan), MP_ROM_PTR(&scan_obj) },
    { MP_ROM_QSTR(MP_QSTR_odds), MP_ROM_PTR(&odds_obj) },
    { MP_ROM_QSTR(MP_QSTR_rivals), MP_ROM_PTR(&rivals_obj) },
    { MP_ROM_QSTR(MP_QSTR_consider), MP_ROM_PTR(&consider_obj) },
    { MP_ROM_QSTR(MP_QSTR_chance), MP_ROM_PTR(&chance_obj) },
};
static MP_DEFINE_CONST_DICT(globals, globals_table);

const mp_obj_module_t llm_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&globals,
};
MP_REGISTER_MODULE(MP_QSTR_llm, llm_module);

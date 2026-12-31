// `import radio`: reads the registers inside the Wi-Fi chip (CYW43439), past its firmware.
// Only on boards that have one.
//
//     radio.read(address, size)          -> a register on the chip's internal bus
//     radio.phy(d11, register)           -> a register of the radio's signal processor (PHY)
//     radio.table(d11, ports, id, first, out)
//                                        fills `out`, 4 bytes an entry, from a PHY table
//     radio.shm(d11, first, out)         fills `out` from the 802.11 core's shared memory,
//                                        starting at byte `first`
//
// `d11` is the address of the chip's 802.11 core and `ports` is the PHY's (table address,
// data high, data low) registers. The PHY is reached through one address and one data
// register, which the chip's own firmware uses too. So `phy` and `table` put the address
// back afterwards, and return None or False if the firmware used it in the middle. Shared
// memory works the same way, through a pair of registers of its own.
#include "py/runtime.h"

#if MICROPY_PY_NETWORK_CYW43
#include "lib/cyw43-driver/src/cyw43.h"

#define PHY_ADDR 0x3FC // 16 bits, with the 16 bits of data straight after
#define OBJ_ADDR 0x160 // 32 bits each
#define OBJ_DATA 0x164
#define OBJ_SHM 0x10000
#define MAX_ENTRIES 128 // about 4 ms, with Wi-Fi traffic held up meanwhile

static void enter(void) {
    if (!cyw43_is_initialized(&cyw43_state) || cyw43_poll == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("Wi-Fi is off"));
    }
    CYW43_THREAD_ENTER;
    cyw43_ll_bus_sleep(&cyw43_state.cyw43_ll, false);
}

static void leave(void) {
    CYW43_THREAD_EXIT;
}

static uint32_t read32(uint32_t addr) {
    return cyw43_ll_read_backplane_reg(&cyw43_state.cyw43_ll, addr);
}

static void write16(uint32_t addr, uint16_t value) {
    uint8_t buf[4] = {value & 0xFF, value >> 8};
    cyw43_ll_write_backplane_mem(&cyw43_state.cyw43_ll, addr, 2, buf);
}

static uint16_t theirs; // the address the firmware last chose, to put back

// False if the firmware changed the address before the data was read.
static bool phy_read(uint32_t d11, uint16_t reg, uint16_t *value) {
    write16(d11 + PHY_ADDR, reg);
    uint32_t both = read32(d11 + PHY_ADDR);
    *value = both >> 16;
    if ((both & 0xFFFF) == reg) {
        return true;
    }
    theirs = both;
    return false;
}

static void phy_write(uint32_t d11, uint16_t reg, uint16_t value) {
    // One transfer sets both, so nothing can come between them.
    cyw43_ll_write_backplane_reg(&cyw43_state.cyw43_ll, d11 + PHY_ADDR, reg | (uint32_t)value << 16);
}

static mp_obj_t radio_read(mp_obj_t addr_in, mp_obj_t size_in) {
    uint32_t addr = mp_obj_get_int_truncated(addr_in);
    mp_int_t size = mp_obj_get_int(size_in);
    if ((size != 1 && size != 2 && size != 4) || addr & (size - 1)) {
        mp_raise_ValueError(NULL);
    }
    uint32_t word = 0;
    enter();
    int err = cyw43_ll_read_backplane_mem(&cyw43_state.cyw43_ll, addr, size, (uint8_t *)&word);
    leave();
    if (err < 0) {
        mp_raise_OSError(-err);
    }
    return mp_obj_new_int_from_uint(size == 4 ? word : word & ((1u << 8 * size) - 1));
}
static MP_DEFINE_CONST_FUN_OBJ_2(radio_read_obj, radio_read);

static mp_obj_t radio_phy(mp_obj_t d11_in, mp_obj_t reg_in) {
    uint32_t d11 = mp_obj_get_int_truncated(d11_in);
    uint16_t reg = mp_obj_get_int(reg_in), value;
    enter();
    theirs = read32(d11 + PHY_ADDR);
    bool ok = phy_read(d11, reg, &value);
    write16(d11 + PHY_ADDR, theirs);
    leave();
    return ok ? MP_OBJ_NEW_SMALL_INT(value) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(radio_phy_obj, radio_phy);

static mp_obj_t radio_table(size_t n_args, const mp_obj_t *args) {
    uint32_t d11 = mp_obj_get_int_truncated(args[0]);
    mp_obj_t *ports;
    mp_obj_get_array_fixed_n(args[1], 3, &ports);
    uint16_t at = mp_obj_get_int(ports[0]), high = mp_obj_get_int(ports[1]), low = mp_obj_get_int(ports[2]);
    mp_int_t id = mp_obj_get_int(args[2]), first = mp_obj_get_int(args[3]);
    mp_buffer_info_t out;
    mp_get_buffer_raise(args[4], &out, MP_BUFFER_WRITE);
    size_t n = out.len / 4;
    if (id < 0 || id > 63 || first < 0 || n > MAX_ENTRIES || first + n > 1024) {
        mp_raise_ValueError(NULL);
    }
    uint8_t *to = out.buf;
    uint16_t old;
    enter();
    theirs = read32(d11 + PHY_ADDR);
    bool ok = phy_read(d11, at, &old);
    if (ok) {
        phy_write(d11, at, id << 10 | first);
        for (size_t i = 0; ok && i < n; i++) {
            uint16_t h, l;
            // The low half goes last: reading it moves the table on to its next entry.
            ok = phy_read(d11, high, &h) && phy_read(d11, low, &l);
            if (ok) {
                *to++ = l & 0xFF;
                *to++ = l >> 8;
                *to++ = h & 0xFF;
                *to++ = h >> 8;
            }
        }
        phy_write(d11, at, old);
    }
    write16(d11 + PHY_ADDR, theirs);
    leave();
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(radio_table_obj, 5, 5, radio_table);

static mp_obj_t radio_shm(mp_obj_t d11_in, mp_obj_t first_in, mp_obj_t out_in) {
    uint32_t d11 = mp_obj_get_int_truncated(d11_in);
    mp_int_t first = mp_obj_get_int(first_in);
    mp_buffer_info_t out;
    mp_get_buffer_raise(out_in, &out, MP_BUFFER_WRITE);
    size_t n = out.len / 4;
    if (first < 0 || first & 3 || n > MAX_ENTRIES || first + 4 * n > 0x10000) {
        mp_raise_ValueError(NULL);
    }
    uint8_t *to = out.buf;
    bool ok = true;
    enter();
    uint32_t before = read32(d11 + OBJ_ADDR);
    for (size_t i = 0; ok && i < n; i++) {
        uint32_t at = OBJ_SHM | (first / 4 + i);
        cyw43_ll_write_backplane_reg(&cyw43_state.cyw43_ll, d11 + OBJ_ADDR, at);
        uint32_t word = read32(d11 + OBJ_DATA), now = read32(d11 + OBJ_ADDR);
        ok = now == at;
        if (!ok) {
            before = now;
        }
        for (int b = 0; b < 32; b += 8) {
            *to++ = word >> b;
        }
    }
    cyw43_ll_write_backplane_reg(&cyw43_state.cyw43_ll, d11 + OBJ_ADDR, before);
    leave();
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_3(radio_shm_obj, radio_shm);

static const mp_rom_map_elem_t globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_radio) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&radio_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_phy), MP_ROM_PTR(&radio_phy_obj) },
    { MP_ROM_QSTR(MP_QSTR_table), MP_ROM_PTR(&radio_table_obj) },
    { MP_ROM_QSTR(MP_QSTR_shm), MP_ROM_PTR(&radio_shm_obj) },
};
static MP_DEFINE_CONST_DICT(globals, globals_table);

const mp_obj_module_t radio_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&globals,
};
MP_REGISTER_MODULE(MP_QSTR_radio, radio_module);
#endif

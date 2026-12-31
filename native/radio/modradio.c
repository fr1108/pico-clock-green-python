// `import radio`: reads the registers inside the Wi-Fi chip (CYW43439), past its firmware.
// Only on boards that have one.
//
//     radio.read(address, size)          -> a register on the chip's internal bus
//     radio.phy(d11, register)           -> a register of the radio's signal processor (PHY)
//     radio.table(d11, id, first, out)   fills `out`, 4 bytes an entry, from a PHY table
//     radio.state(d11)                   -> (is the chip told to stay awake, what its
//                                        microcode is doing; 4 is asleep)
//
// `d11` is the address of the chip's 802.11 core. The PHY is reached through one address and
// one data register, which the chip's own firmware uses too. So `phy` and `table` put
// everything back afterwards, and return None or False if the firmware used it in the
// middle. They keep the radio awake meanwhile, and raise OSError if the chip has stopped
// answering, after which it needs a restart.
//
// This PHY is Broadcom's "LCN20". Its table registers were worked out from the way the
// chip's own code and its close relatives' use them.
#include "py/mphal.h"
#include "py/runtime.h"

#if MICROPY_PY_NETWORK_CYW43
#include "lib/cyw43-driver/src/cyw43.h"

#define CHIP_ID 0x18000000
#define MAC_CONTROL 0x120
#define MAC_WAKE (1u << 26)
#define OBJ_ADDR 0x160 // shared memory is reached through this pair, 32 bits each
#define OBJ_DATA 0x164
#define OBJ_MICROCODE_STATE (0x10000 | 0x40 / 4)
#define ASLEEP 4
#define PHY_ADDR 0x3FC // 16 bits, with the 16 bits of data straight after

#define TABLE_ID 0x00D
#define TABLE_AT 0x00E
#define TABLE_LOW 0x456
#define TABLE_HIGH 0x457
#define TABLE_ACCESS 0x9A5 // bit 1 is set while tables are being used
#define MAX_ENTRIES 128 // about 6 ms, with Wi-Fi traffic held up meanwhile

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

static void write32(uint32_t addr, uint32_t value) {
    cyw43_ll_write_backplane_reg(&cyw43_state.cyw43_ll, addr, value);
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
    write32(d11 + PHY_ADDR, reg | (uint32_t)value << 16);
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

static uint32_t microcode_state(uint32_t d11) {
    uint32_t before = read32(d11 + OBJ_ADDR);
    write32(d11 + OBJ_ADDR, OBJ_MICROCODE_STATE);
    uint32_t state = read32(d11 + OBJ_DATA) & 0xFFFF;
    write32(d11 + OBJ_ADDR, before);
    return state;
}

static uint32_t chip;
static bool was_awake;

// Hold the radio awake: its PHY can't be read while it sleeps.
static bool wake(uint32_t d11) {
    chip = read32(CHIP_ID);
    uint32_t control = read32(d11 + MAC_CONTROL);
    was_awake = control & MAC_WAKE;
    if (chip == 0 || chip == 0xFFFFFFFF || control == 0xFFFFFFFF) {
        return false;
    }
    if (!was_awake) {
        write32(d11 + MAC_CONTROL, control | MAC_WAKE);
        mp_hal_delay_us_fast(40);
    }
    for (int i = 0; i < 200; i++) {
        if (microcode_state(d11) != ASLEEP) {
            return true;
        }
        mp_hal_delay_us_fast(10);
    }
    return false;
}

static void finish(uint32_t d11, bool awake) {
    if (!was_awake) {
        uint32_t control = read32(d11 + MAC_CONTROL);
        if (control != 0xFFFFFFFF) {
            write32(d11 + MAC_CONTROL, control & ~MAC_WAKE);
        }
    }
    bool same = read32(CHIP_ID) == chip;
    leave();
    if (!awake || !same) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("the Wi-Fi chip isn't answering"));
    }
}

static mp_obj_t radio_state(mp_obj_t d11_in) {
    uint32_t d11 = mp_obj_get_int_truncated(d11_in);
    enter();
    bool told = read32(d11 + MAC_CONTROL) & MAC_WAKE;
    uint32_t state = microcode_state(d11);
    leave();
    mp_obj_t both[] = {mp_obj_new_bool(told), MP_OBJ_NEW_SMALL_INT(state)};
    return mp_obj_new_tuple(2, both);
}
static MP_DEFINE_CONST_FUN_OBJ_1(radio_state_obj, radio_state);

static mp_obj_t radio_phy(mp_obj_t d11_in, mp_obj_t reg_in) {
    uint32_t d11 = mp_obj_get_int_truncated(d11_in);
    uint16_t reg = mp_obj_get_int(reg_in), value = 0;
    enter();
    bool ok = false, awake = wake(d11);
    if (awake) {
        theirs = read32(d11 + PHY_ADDR);
        ok = phy_read(d11, reg, &value);
        write16(d11 + PHY_ADDR, theirs);
    }
    finish(d11, awake);
    return ok ? MP_OBJ_NEW_SMALL_INT(value) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(radio_phy_obj, radio_phy);

static bool read_table(uint32_t d11, uint16_t id, uint16_t first, uint8_t *to, size_t n) {
    uint16_t access, old_id, old_at, id_now;
    if (!phy_read(d11, TABLE_ACCESS, &access) || !phy_read(d11, TABLE_ID, &old_id)
        || !phy_read(d11, TABLE_AT, &old_at)) {
        return false;
    }
    phy_write(d11, TABLE_ACCESS, access | 2);
    phy_write(d11, TABLE_ID, id);
    bool ok = true;
    for (size_t i = 0; ok && i < n; i++) {
        uint16_t low, high;
        phy_write(d11, TABLE_AT, first + i);
        ok = phy_read(d11, TABLE_LOW, &low) && phy_read(d11, TABLE_HIGH, &high);
        if (ok) {
            *to++ = low & 0xFF;
            *to++ = low >> 8;
            *to++ = high & 0xFF;
            *to++ = high >> 8;
        }
    }
    // The microcode uses the tables too, by a route of its own.
    ok = ok && phy_read(d11, TABLE_ID, &id_now) && id_now == id;
    phy_write(d11, TABLE_ID, old_id);
    phy_write(d11, TABLE_AT, old_at);
    phy_write(d11, TABLE_ACCESS, access);
    return ok;
}

static mp_obj_t radio_table(size_t n_args, const mp_obj_t *args) {
    uint32_t d11 = mp_obj_get_int_truncated(args[0]);
    mp_int_t id = mp_obj_get_int(args[1]), first = mp_obj_get_int(args[2]);
    mp_buffer_info_t out;
    mp_get_buffer_raise(args[3], &out, MP_BUFFER_WRITE);
    size_t n = out.len / 4;
    // The number is 6 bits, so 0x40 is 0 again. 0x1F to 0x21 stop the chip, probably because
    // their clock is off.
    if (id < 0 || id > 0x3F || (id >= 0x1F && id <= 0x21) || first < 0 || n > MAX_ENTRIES || first + n > 0x1000) {
        mp_raise_ValueError(NULL);
    }
    enter();
    bool ok = false, awake = wake(d11);
    if (awake) {
        theirs = read32(d11 + PHY_ADDR);
        ok = read_table(d11, id, first, out.buf, n);
        write16(d11 + PHY_ADDR, theirs);
    }
    finish(d11, awake);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(radio_table_obj, 4, 4, radio_table);

static const mp_rom_map_elem_t globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_radio) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&radio_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_phy), MP_ROM_PTR(&radio_phy_obj) },
    { MP_ROM_QSTR(MP_QSTR_table), MP_ROM_PTR(&radio_table_obj) },
    { MP_ROM_QSTR(MP_QSTR_state), MP_ROM_PTR(&radio_state_obj) },
};
static MP_DEFINE_CONST_DICT(globals, globals_table);

const mp_obj_module_t radio_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&globals,
};
MP_REGISTER_MODULE(MP_QSTR_radio, radio_module);
#endif

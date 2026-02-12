#include "pio_helper.h"
#include "hardware/pio.h"
#include "pico/stdlib.h"

// blink_program_init is generated into a PIO header by CMake (blink.pio.h).
// That generated header defines the helper function; to avoid multiple
// definition when included into multiple .c files, declare it here as extern
// and include the generated header only in the primary translation unit.
extern void blink_program_init(PIO pio, uint sm, uint offset, uint pin);

void pio_blink_init(PIO pio, uint sm, uint offset, uint pin, float clkdiv) {
    blink_program_init(pio, sm, offset, pin);
    pio_sm_set_clkdiv(pio, sm, clkdiv);
    pio_sm_set_enabled(pio, sm, true);
}

void blink_pin_forever(PIO pio, uint sm, uint offset, uint pin, float clkdiv, const uint32_t *sdm_int_buf, size_t int_count) {
    pio_blink_init(pio, sm, offset, pin, clkdiv);
    while (true) {
        for (size_t i = 0; i < int_count; ++i) {
            pio_sm_put_blocking(pio, sm, sdm_int_buf[i]);
        }
    }
}

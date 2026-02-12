#ifndef PIO_HELPER_H
#define PIO_HELPER_H

#include "hardware/pio.h"

void pio_blink_init(PIO pio, uint sm, uint offset, uint pin, float clkdiv);
void blink_pin_forever(PIO pio, uint sm, uint offset, uint pin, float clkdiv, const uint32_t *sdm_int_buf, size_t int_count);

#endif // PIO_HELPER_H

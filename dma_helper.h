#ifndef DMA_HELPER_H
#define DMA_HELPER_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include "hardware/pio.h"

// Initialize a pipelined DMA channel that continuously transfers `words` 32-bit
// words from the memory buffer `dma_buf` to the PIO TX FIFO for state machine
// `sm` on `pio`.
// The transfer will automatically restart when it completes (via IRQ), so the
// caller can update the contents of `dma_buf` (for example with memcpy) to
// change what is sent. Returns the DMA channel number on success, or a
// negative error code on failure.
int init_dma_for_pio_tx_pipe(PIO pio, uint sm, volatile uint32_t *dma_buf, size_t words);

// Trigger a DMA transfer using the currently configured `dma_pipe_buf` and
// word count. Call this from the main thread after updating the buffer
// contents to request a new transmission. The DMA IRQ handler no longer
// automatically restarts the transfer; caller must explicitly call this to
// start a new round.
void dma_restart_pipe(void);

// Set the DMA pipe buffer pointer. Call this to change which memory buffer
// the DMA will read from on the next `dma_restart_pipe()`.
void dma_set_pipe_buf(volatile uint32_t *dma_buf);

// Query whether the DMA pipe is currently idle (i.e. not doing a transfer).
bool dma_pipe_is_idle(void);

#endif // DMA_HELPER_H

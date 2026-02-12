#include "dma_helper.h"
#include <hardware/dma.h>
#include <hardware/irq.h>
#include <stdint.h>
#include <string.h>

// We'll allocate one channel and set it up to transfer from a memory buffer to
// the PIO TX FIFO. When the transfer completes we'll clear the IRQ and
// reconfigure/arm the channel so it continues to run. This provides a simple
// pipelined behavior where the main loop can update the buffer contents.

static int dma_chan_pipe = -1;
static volatile uint32_t *dma_pipe_buf = NULL;
static size_t dma_pipe_words = 0;
// flag set by IRQ to indicate the transfer completed and pipe is idle
static volatile bool dma_pipe_idle = true;

static void dma_pipe_irq_handler(void) {
	// Defensive check
	if (dma_chan_pipe < 0) return;

	// Clear the IRQ for the channel
	dma_hw->ints0 = 1u << dma_chan_pipe;

	// Mark the pipe idle; do NOT automatically restart here. The caller
	// should call dma_restart_pipe() after updating the buffer to begin a
	// new transfer. This avoids the DMA continuously re-reading the same
	// buffer while the main thread is trying to update it.
	dma_pipe_idle = true;
}

int init_dma_for_pio_tx_pipe(PIO pio, uint sm, volatile uint32_t *dma_buf, size_t words) {
	if (!dma_buf || words == 0) return -1;

	if (dma_chan_pipe >= 0) {
		// already initialized
		return dma_chan_pipe;
	}

	dma_chan_pipe = dma_claim_unused_channel(true);
	if (dma_chan_pipe < 0) return -2;

	// store the pointer and word count; caller may update the pointer later
	dma_pipe_buf = dma_buf;
	dma_pipe_words = words;

	dma_channel_config c = dma_channel_get_default_config(dma_chan_pipe);
	channel_config_set_transfer_data_size(&c, DMA_SIZE_32);
	channel_config_set_read_increment(&c, true);
	channel_config_set_write_increment(&c, false);
	// Pace transfers by pacing the DREQ for the PIO TX FIFO
	channel_config_set_dreq(&c, pio_get_dreq(pio, sm, true));

	// dma_channel_configure is a void function; call it and assume it
	// succeeds under normal conditions. If you need robust error handling
	// consider validating resources before calling.
	dma_channel_configure(dma_chan_pipe, &c,
						  &pio->txf[sm], // write address (PIO TX FIFO)
						  dma_buf,       // read address (buffer)
						  words,         // transfer count (32-bit words)
						  false);        // don't start yet

	// Setup IRQ handler for this channel complete
	irq_set_exclusive_handler(DMA_IRQ_0, dma_pipe_irq_handler);
	irq_set_enabled(DMA_IRQ_0, true);
	dma_channel_set_irq0_enabled(dma_chan_pipe, true);

	// Do not start transfer automatically; caller should call
	// dma_restart_pipe() after updating the buffer contents.
	dma_pipe_idle = true;

	return dma_chan_pipe;
}

// Caller-visible: restart the DMA using the configured buffer. Safe to call
// from the main thread. Will do nothing if the pipe is already active or
// the channel/buffer are invalid.
void dma_restart_pipe(void) {
	if (dma_chan_pipe < 0 || dma_pipe_buf == NULL) return;

	// Only start if currently idle. This avoids stomping an in-flight
	// transfer.
	if (!dma_pipe_idle) return;

	dma_pipe_idle = false;
	// set read address and trigger transfer
	dma_channel_set_read_addr(dma_chan_pipe, (void *)dma_pipe_buf, true);
}

void dma_set_pipe_buf(volatile uint32_t *dma_buf) {
	// atomic-ish update of the buffer pointer used for future transfers
	dma_pipe_buf = dma_buf;
}

// Return whether DMA pipe is idle (true when not transferring)
bool dma_pipe_is_idle(void) {
	return dma_pipe_idle;
}

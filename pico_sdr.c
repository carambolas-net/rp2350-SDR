#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include "hardware/pio.h"
#include "hardware/dma.h"
#include "hardware/vreg.h"
#include "hardware/clocks.h"
#include "pico/stdlib.h"
#include "blink.pio.h"
#include "dma_helper.h"
#include "pio_helper.h"
#include "usb_recv.h"
#include <string.h>

// 配置
// 系统时钟 = PIO_BIT_RATE，PIO 分频 1.0 -> PIO 频率 = PIO_BIT_RATE
// 输出 0xAAAAAAAA (1010...) -> PIO_BIT_RATE / 2
#define PIO_BIT_RATE 192000000 
#define BUFFER_SIZE_WORDS 16384 // 增加缓冲大小以缓解时序抖动
// 输入数据量（字节）：每个输入位对应一个输出字 (32bits carrier)
#define EXPANDED_USB_BYTES (BUFFER_SIZE_WORDS / 8) // 自动计算输入字节数 (2048)

// Pattern for 75MHz carrier at 150MHz sample rate: 101010...
#define CARRIER_PATTERN 0xAAAAAAAA

// DMA 和 PIO 的功能已拆分到独立模块：
// - dma_helper.h / dma_helper.c
// - pio_helper.h / pio_helper.c

// 软件调制扩展函数：将 USB 接收的所有位扩展为载波
void expand_data(const uint8_t *src, uint32_t *dst, size_t num_bytes) {
    for (size_t i = 0; i < num_bytes; ++i) {
        uint8_t b = src[i];
        for (int j = 7; j >= 0; --j) {
            // 如果位为 1，发送载波；否则发送 0
            if ((b >> j) & 1) {
                *dst++ = CARRIER_PATTERN;
            } else {
                *dst++ = 0;
            }
        }
    }
}

int main()
{
    // 设置系统时钟为 PIO_BIT_RATE
    // vreg_set_voltage(VREG_VOLTAGE_1_25); 
    // sleep_ms(10);
    set_sys_clock_khz(192000, true);

    stdio_init_all();
    usb_recv_init();
    // sleep_ms(7000); // 等待 USB 串口就绪
    // PIO 闪烁示例
    PIO pio = pio0;
    uint offset = pio_add_program(pio, &blink_program);
    printf("Loaded program at %d\n", offset);

    // 全速运行 PIO (150MHz)
    float clkdiv = 1.0f;

    pio_blink_init(pio, 0, offset, 16, clkdiv);


    size_t words = BUFFER_SIZE_WORDS;
    size_t bytes_per_buf = words * sizeof(uint32_t);
    // 双缓冲
    static uint32_t dma_buf_0[BUFFER_SIZE_WORDS];
    static uint32_t dma_buf_1[BUFFER_SIZE_WORDS];
    static uint8_t usb_temp_buf[EXPANDED_USB_BYTES]; // 1024 bytes

    // 初始填充缓冲区 0
    uint32_t bytes_received = 0;
    uint8_t *ptr = usb_temp_buf;
    while (bytes_received < EXPANDED_USB_BYTES) {
        usb_recv_task();
        bytes_received += usb_recv_data(ptr + bytes_received, EXPANDED_USB_BYTES - bytes_received);
    }
    // 调制扩展到 dma_buf_0
    expand_data(usb_temp_buf, dma_buf_0, EXPANDED_USB_BYTES);

    int dma_chan = init_dma_for_pio_tx_pipe(pio, 0, dma_buf_0, words);
    if (dma_chan < 0) {
        return 1;
    }

    // Start transmission with buf 0
    dma_set_pipe_buf(dma_buf_0);
    dma_restart_pipe(); 

    // 循环：填充下一个缓冲区、等待 DMA、交换缓冲区
    uint32_t *next_buf = dma_buf_1;

    // 临时的小缓冲用于分块接收和处理，避免在一个大块中长时间占用 CPU
    // USB 每个微帧通常传输 64~1024 字节，这里使用较小的块以便及时处理
    uint8_t process_chunk[64]; 

    while (true) {
        // 当 DMA 正在传输当前缓冲区时，从 USB 填充 next_buf
        // 改进：交错执行接收和扩频调制，利用接收间隙进行计算，防止最后集中计算导致 DMA 欠压(underflow)
        
        size_t total_processed_bytes = 0;
        
        while (total_processed_bytes < EXPANDED_USB_BYTES) {
            usb_recv_task();
            
            // 计算本次需要读取的剩余字节数，如果不满 chunk 大小则只读剩余部分
            size_t remaining = EXPANDED_USB_BYTES - total_processed_bytes;
            size_t request_len = (remaining > sizeof(process_chunk)) ? sizeof(process_chunk) : remaining;

            // 尝试读取一小块数据
            uint32_t n = usb_recv_data(process_chunk, request_len);
            
            if (n > 0) {
                // 读取到数据后立即进行扩频调制，写入到 next_buf 的对应位置
                // 每个输入字节产生 8 个 32位字
                uint32_t *dst_ptr = next_buf + (total_processed_bytes * 8);
                expand_data(process_chunk, dst_ptr, n);
                
                total_processed_bytes += n;
            }
        }
        
        // 此时 next_buf 已完全填充完毕

        // 等待 DMA 完成前一次传输
        // 注意：严格来说应检查 DMA 是否处于“饿死”状态，但这里我们只是确保
        // 在 DMA 仍可能读取时不切换缓冲区指针。
        // dma_set_pipe_buf 设置的是下一个读取地址。
        // DMA 辅助代码可能使用链式传输或重启通道的方式。
        // 如果 dma_restart_pipe() 会重启通道，则必须保证前一次传输已完成。
        while (!dma_pipe_is_idle()) {
            // 紧循环 —— 此处也可处理其他事务
        }

        // 触发下一次传输
        dma_set_pipe_buf(next_buf);
        dma_restart_pipe();

        // 交换缓冲区
        if (next_buf == dma_buf_0) {
            next_buf = dma_buf_1;
        } else {
            next_buf = dma_buf_0;
        }
    }


    return 0; // unreachable
}

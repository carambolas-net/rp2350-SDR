#include "pico/stdlib.h"
#include "tusb.h"
#include "usb_recv.h"

void usb_recv_init(void) {
    tusb_init();
}

void usb_recv_task(void) {
    tud_task();
}

uint32_t usb_recv_data(uint8_t *buffer, uint32_t len) {
    // 检查是否有数据可以读取
    // tud_vendor_available() 返回可用的字节数
    if (tud_vendor_available()) {
        // 读取数据到 buffer
        uint32_t count = tud_vendor_read(buffer, len);
        return count;
    }
    
    return 0;
}

// 可选：实现收到数据时的回调函数 (需要在 tusb_config.h 中配置)
// void tud_vendor_rx_cb(uint8_t itf) {
//     (void) itf; // 避免未使用参数警告
//     // 这里可以处理接收到的数据通知，或者什么都不做，等待主循环 polling
// }

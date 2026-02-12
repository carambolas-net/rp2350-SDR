#ifndef USB_RECV_H
#define USB_RECV_H

#include <stdint.h>

// 初始化 USB (对 tusb_init 的封装，如果已经在 main 中调用可忽略)
void usb_recv_init(void);

// USB 任务处理，需要在主循环中不断调用
void usb_recv_task(void);

// 接收来自主机的 Vendor 接口数据
// buffer: 接收数据的缓冲区指针
// len: 缓冲区的最大长度
// 返回值: 实际读取到的字节数
uint32_t usb_recv_data(uint8_t *buffer, uint32_t len);

#endif

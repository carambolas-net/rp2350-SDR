#!/usr/bin/env python3
import argparse
import struct
import time

import usb.core
import usb.util


USB_VID = 0x2E8A
USB_PID = 0x000A
USB_EP_OUT = 0x01


def find_device():
	# 查找并打开设备
	dev = usb.core.find(idVendor=USB_VID, idProduct=USB_PID)
	if dev is None:
		raise RuntimeError("Device not found")
	try:
		# macOS 下通常不需要 detach，失败时忽略
		if dev.is_kernel_driver_active(0):
			dev.detach_kernel_driver(0)
	except (NotImplementedError, usb.core.USBError):
		# macOS/libusb 可能不支持该查询，忽略即可
		pass
	dev.set_configuration()
	return dev


# File-based sending removed; use --wave to choose waveform

import math

def generate_square_wave(n_samples, freq, fs):
    # 生成方波数据 (1-bit) - 使用相位累加器以正确处理小数周期
    # 输入: 频率 freq, 采样率 fs, 长度 n_samples (bits)
    # 输出: 打包好的 bytes (Little Endian uint32 array)

    words = []
    current_word = 0

    phase = 0.0
    phase_inc = freq / fs  # 每采样相位增量，周期范围为 [0,1)

    for i in range(n_samples):
        # 相位小于 0.5 -> 输出 1，否则输出 0（占空比 50% 方波）
        bit = 1 if phase < 0.5 else 0

        # 打包 bits -> uint32 (Little Endian: bit 0 是 LSB)
        if bit:
            current_word |= (1 << (i % 32))

        if (i + 1) % 32 == 0:
            words.append(current_word)
            current_word = 0

        phase += phase_inc
        if phase >= 1.0:
            phase -= 1.0

    # 确保最后一个字也被添加
    if n_samples % 32 != 0:
         words.append(current_word)
    
    return struct.pack(f"<{len(words)}I", *words)


def generate_sdm_tone(n_samples, freq, fs):
    # 生成二阶 Sigma-Delta 调制数据 (1-bit)
    # 输入: 频率 freq 的正弦波, 采样率 fs, 长度 n_samples (bits)
    # 输出: 打包好的 bytes (Little Endian uint32 array)
    
    # 积分器状态
    int1 = 0.0
    int2 = 0.0
    out = -1.0 # 初始输出 (+1 或 -1)
    
    words = []
    current_word = 0
    
    # 幅度系数，避免为了全摆幅导致不稳定，通常取 0.5 - 0.8
    amplitude = 0.7
    
    for i in range(n_samples):
        # 生成输入样本 (-1.0 到 1.0)
        t = i / fs
        inp = amplitude * math.sin(2 * math.pi * freq * t)
        
        # 二阶 SDM 循环
        diff1 = inp - out
        int1 += diff1
        
        diff2 = int1 - out
        int2 += diff2
        
        if int2 >= 0:
            out = 1.0
            bit = 1
        else:
            out = -1.0
            bit = 0
            
        # 打包 bits -> uint32 (Little Endian: bit 0 是 LSB)
        if bit:
            current_word |= (1 << (i % 32))
            
        if (i + 1) % 32 == 0:
            words.append(current_word)
            current_word = 0

    # 确保最后一个字也被添加
    if n_samples % 32 != 0:
         words.append(current_word)
    
    return struct.pack(f"<{len(words)}I", *words)


def main():
    # 命令行参数：可选择文件发送或默认交替流
    parser = argparse.ArgumentParser(description="Stream uint32 data to Pico TinyUSB vendor OUT")
    # 默认采样率 6MHz (USB Full Speed 实际吞吐量限制)
    parser.add_argument("--fs", type=float, default=6000000.0, help="Sampling frequency (Hz)")
    parser.add_argument("--freq", type=float, default=6000000.0, help="Tone frequency (Hz)")
    parser.add_argument("--samples", type=int, default=8192, help="Number of samples (bits) to pre-generate")
    parser.add_argument("--wave", choices=["square", "sdm"], default="square", help="Waveform type: square or sdm (sine)")
    
    args = parser.parse_args()

    # 打开设备
    dev = find_device()

    # Helper: generate alternating 0/1 pattern (max toggle frequency = fs/2)
    def generate_alternating(n_samples):
        words = []
        n_words = (n_samples + 31) // 32
        for _ in range(n_words):
            # LSB-first pattern: 0x5555... -> bits 0101... with bit0 = 1
            words.append(0xAAAAAAAA)
        return struct.pack(f"<{len(words)}I", *words)

    if args.wave == "sdm":
        print(f"Generating SDM Sine Wave: {args.freq} Hz @ {args.fs} Hz, {args.samples} samples")
        data = generate_sdm_tone(args.samples, args.freq, args.fs)
    else:
        # If requested frequency exceeds Nyquist, fall back to alternating pattern
        if args.freq >= (args.fs / 2.0):
            print(f"Requested freq ({args.freq} Hz) >= fs/2 ({args.fs/2.0} Hz). Using alternating 0/1 pattern (max toggle = fs/2).")
            data = generate_alternating(args.samples)
        else:
            print(f"Generating Square Wave: {args.freq} Hz @ {args.fs} Hz, {args.samples} samples")
            data = generate_square_wave(args.samples, args.freq, args.fs)
            
    print(f"Data size: {len(data)} bytes")
    
    while True:
        dev.write(USB_EP_OUT, data, timeout=1000)


if __name__ == "__main__":
    main()

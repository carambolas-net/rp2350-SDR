#!/usr/bin/env python3
import socket
import threading
import queue

import usb.core
import usb.util
import time


USB_VID = 0x2E8A
USB_PID = 0x000A
USB_EP_OUT = 0x01
TCP_PORT = 12345
BUFFER_SIZE = 100  # Queue depth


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

def generate_alternating(samples):
    words = []
    n_words = (samples + 31) // 32
    for _ in range(n_words):
        # LSB-first pattern: 0x5555... -> bits 0101... with bit0 = 1
        words.append(0x55555555)
    return struct.pack(f"<{len(words)}I", *words)

def tcp_producer(q):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('0.0.0.0', TCP_PORT))
        s.listen(1)
        print(f"Listening on TCP {TCP_PORT}...")
        
        while True:
            try:
                conn, addr = s.accept()
                print(f"Connected by {addr}")
                with conn:
                    buf = bytearray()
                    while True:
                        try:
                            data = conn.recv(4096)
                            if not data:
                                break
                            buf.extend(data)
                            while len(buf) >= 8192:
                                try:
                                    q.put(buf[:8192], timeout=2.0)
                                except queue.Full:
                                    print("Warning: Producer blocked (queue full). USB slow?")
                                    q.put(buf[:8192])
                                buf = buf[8192:]
                        except OSError as e:
                            print(f"Socket IO Error: {e}")
                            break
                        except Exception as e:
                            print(f"Producer unexpected error: {e}")
                            break
                print("Disconnected")
            except Exception as e:
                print(f"Server loop error: {e}")
                time.sleep(1)


def main():
    dev = find_device()
    q = queue.Queue(maxsize=BUFFER_SIZE)

    t = threading.Thread(target=tcp_producer, args=(q,), daemon=True)
    t.start()

    print("Starting USB consumer loop...")
    while True:
        try:
            data = q.get()
            dev.write(USB_EP_OUT, data, timeout=2000)
        except usb.core.USBError as e:
            print(f"USB Error: {e}")
            if e.errno == 110: # ETIMEDOUT
                 print("Consider increasing transfer timeout or checking device status.")
        except Exception as e:
           print(f"Consumer Error: {e}")


if __name__ == "__main__":
    main()

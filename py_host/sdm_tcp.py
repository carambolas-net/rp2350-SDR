#!/usr/bin/env python3
import socket
import struct
import math
import time
import wave

# Configuration
TCP_IP = '127.0.0.1'
TCP_PORT = 12345
FS = 6000000.0
F_CARRIER = 200000.0
F_DEV = 75000.0
WAV_FILE = "input.wav"

class TCPClient:
    def __init__(self, ip, port):
        self.ip = ip
        self.port = port
        self.sock = None

    def connect(self):
        print(f"Connecting to {self.ip}:{self.port}...")
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((self.ip, self.port))
        print("Connected!")

    def send(self, data):
        if self.sock:
            self.sock.sendall(data)

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except:
                pass
            self.sock = None
            print("Client disconnected")

class FMModulator:
    def __init__(self, fs, carrier, dev):
        self.fs = fs
        self.carrier = carrier
        self.dev = dev
        self.phase = 0.0
        self.pi2 = 2 * math.pi
        
        self.k1 = self.pi2 * self.carrier / self.fs
        self.k2 = self.pi2 * self.dev / self.fs

    def get_phase_step(self, audio_sample):
        return self.k1 + self.k2 * audio_sample

    def get_next_sample(self, phase_step):
        self.phase += phase_step
        if self.phase > self.pi2:
            self.phase -= self.pi2
        return math.cos(self.phase) * 0.7

class SigmaDeltaModulator:
    def __init__(self):
        self.int1 = 0.0
        self.int2 = 0.0
        self.int3 = 0.0
        self.out = -1.0
    
    def process(self, inp):
        diff1 = inp - self.out
        self.int1 += diff1
        diff2 = self.int1 - self.out
        self.int2 += diff2
        diff3 = self.int2 - self.out
        self.int3 += diff3
        
        if self.int3 >= 0:
            self.out = 1.0
            return 1
        else:
            self.out = -1.0
            return 0

class BitPacker:
    def __init__(self):
        self.current_word = 0
        self.bit_idx = 0
        self.words = []

    def push(self, bit):
        if bit:
            self.current_word |= (1 << self.bit_idx)
        
        self.bit_idx += 1
        if self.bit_idx == 32:
            self.words.append(self.current_word)
            self.current_word = 0
            self.bit_idx = 0
            
    def flush(self):
        w = self.words
        self.words = []
        return w

def stream_audio(client):
    print(f"Streaming {WAV_FILE}...")
    with wave.open(WAV_FILE, 'rb') as wf:
        framerate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        print(f"Format: {framerate}Hz, {n_channels}ch, {sampwidth}byte")
        
        if sampwidth != 2:
            print("Only 16-bit WAV supported")
            return

        # Prepare constants for fast local access
        ratio = FS / framerate
        
        # FM Constants
        pi2 = 2 * math.pi
        k1 = pi2 * F_CARRIER / FS
        k2 = pi2 * F_DEV / FS
        
        # Local variables (Simulate registers)
        bit_acc = 0.0
        phase = 0.0
        
        # SDM State
        int1 = 0.0
        int2 = 0.0
        out = -1.0
        
        # Bit Packer State
        current_word = 0
        bit_idx = 0
        
        # Fast local references
        cos = math.cos
        pack = struct.pack
        readframes = wf.readframes
        
        while True:
            frames = readframes(4096) # Read larger chunks to reduce Python overhead
            if not frames:
                wf.rewind()
                continue
                
            count = len(frames) // (sampwidth * n_channels)
            # Use memoryview/cast for faster unpacking if possible, but struct is standard
            # struct.unpack is actually quite fast for bulk operations
            raw_samples = struct.unpack(f"<{count * n_channels}h", frames)
            
            words = []
            
            # Use simple variable for list append
            words_append = words.append
            
            # Process loop - Manual inlining for performance
            for i in range(0, len(raw_samples), n_channels):
                # 1. Read and Normalize Audio
                # raw_samples[i] is int16. 
                # (sample / 32768.0) -> float -1.0..1.0
                audio_in = raw_samples[i] * 0.00003051757  # Multiply is faster than divide
                
                # 2. Rate Matching (Interpolation)
                bit_acc += ratio
                n_bits = int(bit_acc)
                bit_acc -= n_bits
                
                # 3. Calculate Phase Step (FM)
                # phase_step = k1 + k2 * audio_sample
                phase_step = k1 + k2 * audio_in
                
                # 4. Oversampling Loop (Run n_bits times)
                for _ in range(n_bits):
                    # --- FM Core ---
                    phase += phase_step
                    if phase > pi2:
                        phase -= pi2
                    
                    # Compute FM amplitude (SDM Input)
                    # inp = cos(phase) * 0.7
                    inp = cos(phase) * 0.7
                    
                    # --- SDM Core (CIFF 2nd Order) ---
                    diff1 = inp - out
                    int1 += diff1
                    diff2 = int1 - out
                    int2 += diff2
                    
                    if int2 >= 0:
                        out = 1.0; bit = 1
                    else:
                        out = -1.0; bit = 0
                    
                    # --- Bit Packer Core ---
                    if bit:
                        current_word |= (1 << bit_idx)
                    
                    bit_idx += 1
                    if bit_idx == 32:
                        words_append(current_word)
                        current_word = 0
                        bit_idx = 0
            
            # Send processed block
            if words:
                # Use pack with *words. 
                # Note: If words is very large, *words might hit args limit, 
                # but with 4096 frames it should be approx 4k*125/32 = 15k words, which is fine.
                client.send(pack(f"<{len(words)}I", *words))

def main():
    while True:
        client = TCPClient(TCP_IP, TCP_PORT)
        try:
            client.connect()
            stream_audio(client)
        except ConnectionRefusedError:
            print("Connection refused, retrying in 1s...")
            time.sleep(1)
        except BrokenPipeError:
            print("Connection broken, reconnecting...")
            time.sleep(1)
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(1)
        finally:
            client.close()

if __name__ == "__main__":
    main()

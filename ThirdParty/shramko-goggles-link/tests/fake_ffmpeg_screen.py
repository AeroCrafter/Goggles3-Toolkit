"""Fake ffmpeg for the idle dim tests: H.264-shaped access units at RATE per second, an IDR every GOP, and
the "screen" in the last byte of every picture.

usage: fake_ffmpeg_screen.py <rate> <gop> <screen file>
The screen file holds one byte, read before every picture; a test changes it to change the screen.
"""
import sys
import time

HEAD = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01'
IDR, P = b'\x65', b'\x41'
BODY = b'\x88' * 120


def picture(key, screen):
    return HEAD + (IDR if key else P) + BODY + screen


def main():
    rate, gop, path = float(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    out = sys.stdout.buffer
    n = 0
    t0 = time.perf_counter()
    while True:
        with open(path, 'rb') as f:
            screen = f.read(1) or b'd'
        out.write(picture(n % gop == 0, screen))
        out.flush()
        n += 1
        time.sleep(max(0.0, t0 + n / rate - time.perf_counter()))


if __name__ == '__main__':
    main()

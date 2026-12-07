"""Fake ffmpeg for the keyframe-wait tests: H.264-shaped access units at RATE per second, an IDR every GOP.

usage: fake_ffmpeg_gop.py <rate> <gop>
A capture slower than the session's fps (gdigrab, an overloaded copy path) keeps the GOP in pictures
(-g fps*keyframe_s, force_key_frames mod(n, period)), so the wall-clock keyframe interval grows.
A GOP larger than the run is an encoder that never sends a second keyframe.
"""
import sys
import time

AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
P_AU = b'\x00\x00\x00\x01\x09\x30' + b'\x00\x00\x00\x01\x41' + b'\x9a' * 60


def main():
    rate, gop = float(sys.argv[1]), int(sys.argv[2])
    out = sys.stdout.buffer
    n = 0
    t0 = time.perf_counter()
    while True:
        out.write(AU if n % gop == 0 else P_AU)
        out.flush()
        n += 1
        time.sleep(max(0.0, t0 + n / rate - time.perf_counter()))


if __name__ == '__main__':
    main()

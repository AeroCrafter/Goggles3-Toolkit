"""Fake ffmpeg for tests/test_sender_stall.py: writes H.264-shaped access units to stdout.

usage: fake_ffmpeg_d1.py <mode> ; mode 'noisy' = 100 AU/s plus one ~120-byte stderr line per AU
(what -fps_mode passthrough printed with ddagrab), 'stall' = 20 AUs then silence with the
process still alive.
"""
import sys
import time

AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
P_AU = b'\x00\x00\x00\x01\x09\x30' + b'\x00\x00\x00\x01\x41' + b'\x9a' * 60
LINE = (b'[h264 @ 0000022e3d622340] Application provided invalid, non monotonically increasing dts '
        b'to muxer in stream 0: 8 >= 8\n')


def main():
    mode = sys.argv[1]
    out, err = sys.stdout.buffer, sys.stderr.buffer
    n = 0
    while True:
        # 'gop' (train-1 D6): an IDR every 100 AUs (1 s at 100 fps), P slices between, noisy stderr
        out.write(AU if mode != 'gop' or n % 100 == 0 else P_AU)
        if mode == 'gop':
            err.write(LINE)
            err.flush()
        out.flush()
        n += 1
        if mode == 'noisy':
            err.write(LINE)
            err.flush()
        if mode == 'stall' and n >= 20:
            time.sleep(3600)
        time.sleep(0.01)


if __name__ == '__main__':
    main()

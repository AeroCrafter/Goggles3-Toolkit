#!/usr/bin/env python3
"""vtx_acceptance.py — one-command acceptance test for a real analog FPV VTX.

Run with the goggles connected (ADB mode, daemon installed):

  tools/analog/vtx_acceptance.py                 # scan, lock strongest, watch 60 s
  tools/analog/vtx_acceptance.py --band R --ch 1 # lock Raceband R1 (5658 MHz)
  tools/analog/vtx_acceptance.py --minutes 5     # longer watch window

What it does:
  1. verifies the daemon is alive (g3_analog_flash.py install if not),
  2. switches to analog source / requested channel and locks the frequency,
  3. watches cvbs / signal / antenna / mode for transitions,
  4. when cvbs=1 (real analog picture) it pulls the 640x360 canvas as PNG proof,
  5. optionally (--nr-proof) toggles noise reduction off/on and measures the
     temporal pixel noise on the live decoded picture to quantify the NR gain,
  6. writes everything to docs/evidence/vtx-accept-<UTC>/.

Exit code: 0 = video lock seen (or NR proof done), 1 = no VTX lock.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV = "/data/local/tmp/odji"
CANVAS_W, CANVAS_H = 640, 360
BAND_FREQ = {
    "A": [5865, 5845, 5825, 5805, 5785, 5765, 5745, 5725],
    "B": [5733, 5752, 5771, 5790, 5809, 5828, 5847, 5866],
    "E": [5705, 5685, 5665, 5645, 5885, 5905, 5925, 5945],
    "F": [5740, 5760, 5780, 5800, 5820, 5840, 5860, 5880],
    "R": [5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917],
    "H": [5653, 5703, 5753, 5803, 5853, 5903, 5953, 6003],
    "L": [5333, 5373, 5413, 5453, 5493, 5533, 5573, 5613],
    "D": [5362, 5399, 5436, 5473, 5510, 5547, 5584, 5621],
    "U": [5325, 5348, 5371, 5394, 5417, 5440, 5463, 5486],
    "O": [5474, 5492, 5510, 5528, 5546, 5564, 5582, 5600],
}


def adb(*args: str, timeout: float = 30.0) -> subprocess.CompletedProcess:
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)


def sh(cmd: str, timeout: float = 30.0) -> str:
    return adb("shell", cmd, timeout=timeout).stdout


def parse_status() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in sh(f"cat {DEV}/analog.status 2>/dev/null").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def queue(cmd: str) -> None:
    sh(f"echo '{cmd}' >> {DEV}/analog.cmd")


def pull_canvas(path: Path) -> bytes | None:
    r = adb("pull", f"{DEV}/sdr-canvas.bin", str(path))
    if r.returncode != 0 or not path.exists():
        return None
    return path.read_bytes()


def canvas_to_png(raw: bytes, png_path: Path) -> dict[str, str] | None:
    if len(raw) < 64 + CANVAS_W * CANVAS_H * 4:
        return None
    hdr = struct.unpack("<16I", raw[:64])
    px = raw[64:64 + CANVAS_W * CANVAS_H * 4]
    try:
        from PIL import Image
        img = Image.frombytes("RGBA", (CANVAS_W, CANVAS_H), px, "raw", "BGRA").convert("RGB")
        img.resize((1280, 720), Image.NEAREST).save(png_path)
        return {"mode": str(hdr[4]), "freq_mhz": str(hdr[5]), "signal_db": str(struct.unpack("<i", struct.pack("<I", hdr[6]))[0])}
    except Exception:
        return None


def luma(raw: bytes) -> list[float] | None:
    if len(raw) < 64 + CANVAS_W * CANVAS_H * 4:
        return None
    px = raw[64:64 + CANVAS_W * CANVAS_H * 4]
    out = []
    for i in range(0, len(px), 4):
        b, g, r = px[i], px[i + 1], px[i + 2]
        out.append(0.114 * b + 0.587 * g + 0.299 * r)
    return out


def temporal_noise(frames: list[list[float]]) -> float:
    """Average per-pixel std over time (only meaningful on a locked picture)."""
    if len(frames) < 2:
        return 0.0
    n = len(frames[0])
    mean = [0.0] * n
    for f in frames:
        for i, v in enumerate(f):
            mean[i] += v
    for i in range(n):
        mean[i] /= len(frames)
    acc = 0.0
    for f in frames:
        for i, v in enumerate(f):
            d = v - mean[i]
            acc += d * d
    return (acc / (n * len(frames))) ** 0.5


def capture_frames(count: int, interval: float, outdir: Path, tag: str) -> tuple[list[list[float]], bytes | None]:
    frames: list[list[float]] = []
    last_raw = None
    for k in range(count):
        raw = pull_canvas(outdir / f".frame-{tag}-{k}.bin")
        if raw:
            last_raw = raw
            lum = luma(raw)
            if lum:
                frames.append(lum)
        time.sleep(interval)
    for p in outdir.glob(f".frame-{tag}-*.bin"):
        p.unlink(missing_ok=True)
    return frames, last_raw


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", default=None, help="force band (A/B/E/F/R/H/L/D/U/O)")
    ap.add_argument("--ch", type=int, default=None, help="force channel 1..8")
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--nr-proof", action="store_true", help="toggle NR and measure temporal noise on the locked picture")
    args = ap.parse_args()

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outdir = ROOT / "docs" / "evidence" / f"vtx-accept-{stamp}"
    outdir.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        line = f"{dt.datetime.now().strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        log_lines.append(line)

    devlines = adb("devices", "-l").stdout.splitlines()
    if not any("e3t_zv902" in d for d in devlines):
        log("ERROR: DJI Goggles 3 not in ADB mode")
        return 2
    st = parse_status()
    if not st:
        log("ERROR: no analog.status — run the one-click installer first")
        return 2
    log(f"daemon status: mode={st.get('mode')} freq={st.get('freq_mhz')} nr={st.get('nr')} ant={st.get('ant')} lock={st.get('lock')}")

    if args.band and args.ch:
        band = args.band.upper()
        mhz = BAND_FREQ[band][args.ch - 1]
        log(f"locking {band}{args.ch} = {mhz} MHz")
        queue(f"set-mode analog band {band} ch {args.ch} freq {mhz}")
    else:
        log("scanning 47 channels and locking the strongest (source analog)…")
        queue("source analog")
    for _ in range(40):
        time.sleep(0.7)
        st = parse_status()
        if st.get("mode") == "1" and st.get("lock") == "1":
            break
    log(f"locked: mode={st.get('mode')} freq={st.get('freq_mhz')} signal={st.get('signal_db')} dBm lock={st.get('lock')}")

    deadline = time.monotonic() + args.minutes * 60
    locked_once = False
    last = ""
    while time.monotonic() < deadline:
        st = parse_status()
        cur = f"mode={st.get('mode')} freq={st.get('freq_mhz')} sig={st.get('signal_db')} dBm cvbs={st.get('cvbs')} ant={st.get('ant')}"
        if cur != last:
            log(cur)
            last = cur
        if st.get("cvbs") == "1":
            if not locked_once:
                locked_once = True
                raw = pull_canvas(outdir / "canvas-lock.bin")
                png = outdir / "canvas-lock.png"
                meta = canvas_to_png(raw, png) if raw else None
                log(f"CVBS LOCKED — saved {png.name}" + (f" ({meta})" if meta else ""))
                if args.nr_proof:
                    log("NR proof: capturing 20 frames with NR off…")
                    queue("set-nr 0")
                    time.sleep(1.0)
                    f_off, _ = capture_frames(20, 0.12, outdir, "nr-off")
                    queue("set-nr 1")
                    time.sleep(1.0)
                    log("NR proof: capturing 20 frames with NR on…")
                    f_on, raw_on = capture_frames(20, 0.12, outdir, "nr-on")
                    n_off = temporal_noise(f_off)
                    n_on = temporal_noise(f_on)
                    log(f"NR proof: temporal noise off={n_off:.2f} on={n_on:.2f} "
                        f"({(1 - n_on / n_off) * 100:.0f}% lower)" if n_off > 0 else "NR proof: no useful data")
                    if raw_on:
                        canvas_to_png(raw_on, outdir / "canvas-nr-on.png")
            else:
                log("CVBS still locked")
        time.sleep(1.0)

    summary = {
        "band": args.band, "channel": args.ch,
        "final_status": parse_status(), "locked": locked_once,
        "log": log_lines,
    }
    (outdir / "summary.json").write_text(json.dumps(summary, indent=2))
    (outdir / "summary.txt").write_text("\n".join(log_lines) + "\n")
    log(("PASS: analog video lock verified" if locked_once else "no analog video lock in window") + f" — {outdir}")
    return 0 if locked_once else 1


if __name__ == "__main__":
    sys.exit(main())

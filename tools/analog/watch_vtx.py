#!/usr/bin/env python3
"""watch_vtx.py — wait for a real analog FPV VTX to appear and capture proof.

Polls the on-device `s2_sdr_daemon` telemetry (analog.status) and:

  * logs every mode/frequency/signal/cvbs transition,
  * flags a "candidate carrier" when signal stays above the noise threshold,
  * when `cvbs=1` (FM-CVBS video lock = real analog picture) it pulls the live
    640x360 canvas, converts it to PNG and stores status/text snapshots,
  * also saves the canvas periodically while a carrier is present.

Run it with the goggles connected and the daemon in ANALOG/SCAN mode, then
power the VTX (or switch the daemon channel). Evidence goes to
docs/evidence/vtx-<UTC>/.

Usage:
  tools/analog/watch_vtx.py                 # 30 min
  tools/analog/watch_vtx.py --minutes 60
  tools/analog/watch_vtx.py --duration 120  # seconds
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV = "/data/local/tmp/odji"
CANVAS_W, CANVAS_H = 640, 360
NOISE_FLOOR_DBM = -80

# 47 common 5.8 GHz analog FPV channels (band, channel, MHz).
CHANNELS = [
    ("A", 1, 5865), ("A", 2, 5845), ("A", 3, 5825), ("A", 4, 5805),
    ("A", 5, 5785), ("A", 6, 5765), ("A", 7, 5745), ("A", 8, 5725),
    ("B", 1, 5733), ("B", 2, 5752), ("B", 3, 5771), ("B", 4, 5790),
    ("B", 5, 5809), ("B", 6, 5828), ("B", 7, 5847), ("B", 8, 5866),
    ("E", 1, 5705), ("E", 2, 5685), ("E", 3, 5665), ("E", 4, 5645),
    ("E", 5, 5885), ("E", 6, 5905), ("E", 7, 5925), ("E", 8, 5945),
    ("F", 1, 5740), ("F", 2, 5760), ("F", 3, 5780), ("F", 4, 5800),
    ("F", 5, 5820), ("F", 6, 5840), ("F", 7, 5860), ("F", 8, 5880),
    ("R", 1, 5658), ("R", 2, 5695), ("R", 3, 5732), ("R", 4, 5769),
    ("R", 5, 5806), ("R", 6, 5843), ("R", 7, 5880), ("R", 8, 5917),
    ("H", 1, 5653), ("H", 2, 5703), ("H", 3, 5753), ("H", 4, 5803),
    ("H", 5, 5853), ("H", 6, 5903), ("H", 7, 5953),
]

# Off-grid / custom VTX channels: 5 MHz steps over the full G3 Band-4 range.
FINE_CHANNELS = [("X", i, 5470 + 5 * i) for i in range(100)]


def adb(*args: str, timeout: float = 20.0) -> subprocess.CompletedProcess:
    return subprocess.run(["adb", *args], capture_output=True, timeout=timeout)


def sh(cmd: str) -> str:
    r = adb("shell", cmd)
    return r.stdout.decode("utf-8", "replace")


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def save_canvas(outdir: Path, tag: str) -> str | None:
    raw = outdir / f".canvas-{tag}.bin"
    r = adb("pull", f"{DEV}/sdr-canvas.bin", str(raw))
    if r.returncode != 0 or not raw.exists() or raw.stat().st_size < 64:
        return None
    data = raw.read_bytes()
    raw.unlink(missing_ok=True)
    if len(data) < 64 + CANVAS_W * CANVAS_H * 4:
        return None
    png = outdir / f"canvas-{tag}.png"
    try:
        from PIL import Image
        Image.frombytes("RGBA", (CANVAS_W, CANVAS_H),
                        data[64:64 + CANVAS_W * CANVAS_H * 4], "raw", "BGRA") \
            .convert("RGB").resize((1280, 720), Image.NEAREST).save(png)
        return str(png)
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--duration", type=float, default=None, help="seconds (overrides --minutes)")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--once", action="store_true", help="exit after first cvbs lock")
    ap.add_argument("--sweep", action="store_true",
                    help="actively hop the 47 analog channels instead of waiting for a tune")
    ap.add_argument("--fine", action="store_true",
                    help="also sweep 5 MHz off-grid channels 5470..5965 (after each standard sweep)")
    args = ap.parse_args()
    duration = args.duration if args.duration is not None else args.minutes * 60

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outdir = ROOT / "docs" / "evidence" / f"vtx-{stamp}"
    outdir.mkdir(parents=True, exist_ok=True)
    logpath = outdir / "log.txt"

    def log(msg: str) -> None:
        line = f"{dt.datetime.now().strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        with logpath.open("a") as f:
            f.write(line + "\n")

    log(f"watching for analog VTX for {duration:.0f}s, evidence -> {outdir}")
    prev: dict[str, str] = {}
    carrier_since: float | None = None
    last_carrier_canvas = 0.0
    last_summary = 0.0
    locked_seen = False

    r = adb("devices")
    if b"device" not in r.stdout:
        log("ERROR: no adb device — connect/power the goggles and ensure ADB mode")
        return 2

    deadline = time.monotonic() + duration
    sweep_index = 0
    while time.monotonic() < deadline:
        if args.sweep and not locked_seen:
            channels = CHANNELS + (FINE_CHANNELS if args.fine else [])
            band, ch, mhz = channels[sweep_index % len(channels)]
            sweep_index += 1
            sh(f"echo 'set-mode analog band {band} ch {ch} freq {mhz}' >> {DEV}/analog.cmd")
            time.sleep(min(1.5, args.interval))
        st = parse(sh(f"cat {DEV}/analog.status 2>/dev/null"))
        if not st:
            time.sleep(args.interval)
            continue
        mode = st.get("mode", "?")
        freq = st.get("freq_mhz", "?")
        sig = st.get("signal_db", "?")
        cvbs = st.get("cvbs", "0")
        hsync = st.get("hsync", "?")
        link = st.get("link", "0")

        if (st.get("mode"), freq) != (prev.get("mode"), prev.get("freq")):
            log(f"tune: mode={mode} freq={freq}MHz signal={sig}dBm cvbs={cvbs}")
        if cvbs != prev.get("cvbs"):
            log(f"CVBS {'LOCKED' if cvbs == '1' else 'lost'} mode={mode} freq={freq}MHz "
                f"signal={sig}dBm hsync={hsync}")
            if cvbs == "1":
                (outdir / "status-locked.txt").write_text(sh(f"cat {DEV}/analog.status"))
                saved = save_canvas(outdir, f"{freq}MHz-lock-{stamp}")
                if saved:
                    log(f"saved locked canvas -> {saved}")
                locked_seen = True
                if args.once:
                    break
        if cvbs == "1" and time.monotonic() - last_carrier_canvas > 15:
            saved = save_canvas(outdir, f"{freq}MHz-{int(time.time())}")
            last_carrier_canvas = time.monotonic()
            if saved:
                log(f"saved live canvas -> {saved}")

        try:
            level = int(float(sig))
        except ValueError:
            level = -200
        if level > NOISE_FLOOR_DBM and link == "1":
            if carrier_since is None:
                carrier_since = time.monotonic()
                (outdir / f"status-carrier-{freq}MHz.txt").write_text(sh(f"cat {DEV}/analog.status"))
            elif time.monotonic() - carrier_since > 4 and \
                    time.monotonic() - last_carrier_canvas > 20:
                saved = save_canvas(outdir, f"carrier-{freq}MHz-{int(time.time())}")
                last_carrier_canvas = time.monotonic()
                if saved:
                    log(f"candidate carrier on {freq}MHz ({level} dBm) -> {saved}")
        else:
            carrier_since = None

        if time.monotonic() - last_summary > 30:
            last_summary = time.monotonic()
            log(f"… mode={mode} freq={freq}MHz signal={sig}dBm cvbs={cvbs} hsync={hsync}")
        prev = st
        time.sleep(args.interval)

    log("watch finished" + (" — VTX locked and captured" if locked_seen else " — no VTX lock seen"))
    return 0 if locked_seen else 1


if __name__ == "__main__":
    sys.exit(main())

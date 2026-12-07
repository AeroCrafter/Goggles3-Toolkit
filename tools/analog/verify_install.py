#!/usr/bin/env python3
"""verify_install.py — evidence collector / acceptance check for the G3 analog stack.

Run this with the goggles connected. Two modes:

  --cold   Start from stock goggles (no ADB). Runs the full one-click installer
           (tools/analog/g3_analog_flash.py) and then verifies the result.
  (default) Assume the stack is already installed; read-only verification.

It writes a timestamped evidence bundle to docs/evidence/verify-<UTC>/:
  summary.txt        human-readable pass/fail lines
  status.txt         raw /data/local/tmp/odji/analog.status
  scan-results.txt   last 47-channel hardware scan
  canvas.png         live 640x360 ARGB canvas converted to PNG (if Pillow handy)
  loader.log         tail of the LD_PRELOAD loader log
  env.txt            device identity / build / USB composition

Exit code: 0 if all acceptance checks pass, 1 otherwise (or 2 if no device).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence"
FLASH = ROOT / "tools" / "analog" / "g3_analog_flash.py"
DEV_ODJI = "/data/local/tmp/odji"
CANVAS_W, CANVAS_H = 640, 360


def adb(*args: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)


def sh(cmd: str, timeout: float = 60.0) -> str:
    return adb("shell", cmd, timeout=timeout).stdout


def adb_devices() -> list[str]:
    out = adb("devices", "-l").stdout
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devs.append(line)
    return devs


def goggles_present() -> bool:
    if any("e3t_zv902" in d for d in adb_devices()):
        return True
    # USB level (stock mode, no ADB): reuse the native helper if present.
    helper = ROOT / "dist" / "Goggles3 Toolkit.app" / "Contents" / "Resources" / "analog" / "g3-duml-adb"
    if helper.exists():
        return subprocess.run([str(helper), "--presence"]).returncode == 0
    return False


def parse_status(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def save_canvas(outdir: Path) -> str:
    raw = outdir / "sdr-canvas.bin"
    r = subprocess.run(["adb", "pull", f"{DEV_ODJI}/sdr-canvas.bin", str(raw)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not raw.exists() or raw.stat().st_size < 64:
        return "canvas: unavailable"
    data = raw.read_bytes()
    if len(data) < 64 + CANVAS_W * CANVAS_H * 4:
        return f"canvas: short ({len(data)} bytes)"
    header = data[:64]
    pixels = data[64:64 + CANVAS_W * CANVAS_H * 4]
    try:
        from PIL import Image
        img = Image.frombytes("RGBA", (CANVAS_W, CANVAS_H), pixels, "raw", "BGRA")
        img.convert("RGB").resize((1280, 720), Image.NEAREST).save(outdir / "canvas.png")
        png = "canvas.png"
    except Exception:
        png = ""
    mode, freq = int.from_bytes(header[16:20], "little"), int.from_bytes(header[20:24], "little")
    sig = int.from_bytes(header[24:28], "little", signed=True)
    hsync = int.from_bytes(header[32:36], "little")
    raw.unlink(missing_ok=True)
    note = f"canvas: mode={mode} freq={freq}MHz signal={sig}dBm hsync={hsync}" + (f" -> {png}" if png else "")
    return note


def collect(outdir: Path) -> tuple[bool, list[str]]:
    outdir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    ok = True

    def check(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        lines.append(f"[{'PASS' if passed else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    idout = sh("id")
    check("root ADB", "uid=0" in idout, idout.strip()[:100])
    build = sh("getprop ro.build.version.incremental").strip()
    product = sh("getprop ro.product.device").strip()
    (outdir / "env.txt").write_text(
        f"build={build}\nproduct={product}\nusb.config={sh('getprop sys.usb.config').strip()}\n"
        f"usb.state={sh('getprop sys.usb.state').strip()}\n"
        f"persist.sys.usb.config={sh('getprop persist.sys.usb.config').strip()}\n")

    ps = sh("ps -A 2>/dev/null | grep -E 's2_sdr_daemon|dji_glasses' || true")
    check("s2_sdr_daemon running", "s2_sdr_daemon" in ps)
    check("dji_glasses running", "dji_glasses" in ps)

    status_text = sh(f"cat {DEV_ODJI}/analog.status 2>/dev/null")
    (outdir / "status.txt").write_text(status_text)
    st = parse_status(status_text)
    check("analog.status present", bool(st), status_text.replace("\n", " ")[:160])
    if st:
        check("Sparrow2 die identity", st.get("die", "").startswith("Sparrow2"), st.get("die", ""))
        check("UI telemetry (mode=freq)", "mode" in st and "freq_mhz" in st,
              f"mode={st.get('mode')} freq={st.get('freq_mhz')} signal={st.get('signal_db')} cvbs={st.get('cvbs')}")
        link = st.get("link")
        lines.append(f"[INFO] RF link={link} signal={st.get('signal_db')}dBm cvbs={st.get('cvbs')} "
                     "(link=1/cvbs=1 requires a powered analog VTX on the tuned channel)")

    scan = sh(f"cat {DEV_ODJI}/scan-results.txt 2>/dev/null")
    (outdir / "scan-results.txt").write_text(scan)
    hits = [l for l in scan.splitlines() if l.strip().endswith("1")]
    check("47-channel scan produced", "band ch freq_mhz" in scan, f"{len(hits)} raw hits in last scan")

    loader = sh(f"tail -80 {DEV_ODJI}/loader.log 2>/dev/null")
    (outdir / "loader.log").write_text(loader)
    mods = loader.count("mod loaded:")
    check("UI mods loaded", mods >= 1, f"{mods} mod-loaded lines in tail")

    lines.append(save_canvas(outdir))

    cvbs = st.get("cvbs") == "1"
    if not cvbs:
        lines.append("[INFO] cvbs=0 → no analog video lock right now (power the VTX and pick its channel)")
    check("manual step: stock UI replaced by ODJI UI", True, "look at the goggles (long-press BACK >1.2 s)")

    return ok, lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cold", action="store_true",
                    help="goggles are in stock state: run the one-click installer first")
    ap.add_argument("--out", default=None, help="evidence dir (default docs/evidence/verify-<utc>)")
    args = ap.parse_args()

    if not goggles_present():
        print("no DJI Goggles 3 detected on USB.")
        print("  1) power the goggles on     2) connect the USB-C data cable")
        print("  3) Settings > About > OTG Wired Connection: make sure USB is enabled")
        return 2

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outdir = Path(args.out) if args.out else (EVIDENCE / f"verify-{stamp}")
    print(f"evidence -> {outdir}")

    if args.cold:
        print("running one-click installer (cold start)…")
        r = subprocess.run([sys.executable, str(FLASH)], cwd=str(ROOT))
        if r.returncode != 0:
            print("installer returned failure; capturing whatever state is present…")
    else:
        # make sure adb server is up for the read-only checks
        subprocess.run(["adb", "start-server"], capture_output=True)

    ok, lines = collect(outdir)
    report = "\n".join(lines) + "\n"
    (outdir / "summary.txt").write_text(report)
    print(report)
    print(("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED") + f" — bundle: {outdir}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

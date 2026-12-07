# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare normal and low-latency VideoToolbox H.264 encoding on macOS."""

import argparse
import ctypes
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import signal
from statistics import mean
import subprocess
import sys
import tempfile


CANCEL_SIGNALS = tuple(getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP")
                       if hasattr(signal, name))
_starting_tool = False
_pending_cancel = None


def complete_tool_start():
    """Enable immediate cancellation once the child handle is owned."""
    global _starting_tool, _pending_cancel
    _starting_tool = False
    signal_number, _pending_cancel = _pending_cancel, None
    if signal_number is not None:
        raise Cancelled(signal_number)


def command(args, *, timeout, stderr=None):
    """Run local tooling in its own process group, including compiler subprocesses."""
    global _starting_tool
    # A signal in the spawn window is replayed once the process handle is owned.
    _starting_tool = True
    try:
        process = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if stderr is None else stderr,
            start_new_session=True,
        )
    except BaseException:
        complete_tool_start()
        raise
    with process:
        try:
            complete_tool_start()
            stdout, errors = process.communicate(timeout=timeout)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise
        if process.returncode:
            diagnostic = errors or stdout
            if stderr is not None:
                stderr.seek(max(0, stderr.tell() - 4096))
                diagnostic = stderr.read()
            lines = diagnostic.decode(errors="replace").splitlines()
            detail = "\n".join(line for line in lines if "Last message repeated" not in line)[-2000:].strip()
            raise RuntimeError(f"{args[0]} exited with status {process.returncode}\n{detail}")
        return stdout


def seconds(text):
    try:
        value = Decimal(text)
        if value.is_finite() and 0 <= value <= 600:
            return value
    except InvalidOperation:
        pass
    raise argparse.ArgumentTypeError("expected seconds between 0 and 600")


def frame_budget(value, fps):
    # Match the original rounded frame budget (ties round up).
    return int((value * fps).to_integral_value(rounding=ROUND_HALF_UP))


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fps", type=int, choices=(50, 60, 100), default=100)
    parser.add_argument("--workload", choices=("moving", "static", "cuts", "detail"), default=None)
    parser.add_argument("--display", type=int, metavar="INDEX", help="capture this display explicitly, starting at 0")
    parser.add_argument("--bitrate", type=int, default=40_000_000, help="requested bits per second (default 40000000)")
    parser.add_argument("--warmup", type=seconds, default=Decimal(3), metavar="SECONDS")
    parser.add_argument("--duration", type=seconds, default=Decimal(20), metavar="SECONDS")
    parser.add_argument("--repeats", type=int, default=1, metavar="PAIRS")
    parser.add_argument("--ffmpeg", type=Path, metavar="PATH", help="explicit FFmpeg binary for stream checks")
    parser.add_argument("--frame-data", action="store_true", help="include timing and counters for each frame in JSON")
    args = parser.parse_args()
    args.warmup_frames = frame_budget(args.warmup, args.fps)
    args.measured_frames = frame_budget(args.duration, args.fps)
    if not args.measured_frames:
        parser.error("--duration must round to at least one frame at the requested rate")
    if not 1 <= args.repeats <= 20:
        parser.error("--repeats must be between 1 and 20")
    if not 1 <= args.bitrate <= 2_147_483_647:
        parser.error("--bitrate must be between 1 and 2147483647 bits per second")
    if args.display is not None and (args.display < 0 or args.workload is not None):
        parser.error("--display needs a non-negative index and cannot be combined with --workload")
    if args.ffmpeg is not None:
        args.ffmpeg = args.ffmpeg.resolve()
        if not args.ffmpeg.is_file() or not os.access(args.ffmpeg, os.X_OK):
            parser.error("--ffmpeg must point to an executable file")
    return args


def build(directory):
    if sys.platform != "darwin":
        raise RuntimeError("this benchmark needs macOS 13 or newer")
    version = platform.mac_ver()[0]
    if not version or int(version.split(".")[0]) < 13:
        raise RuntimeError("this benchmark needs macOS 13 or newer")
    xcrun = ["/usr/bin/xcrun", "--sdk", "macosx"]
    try:
        compiler = command(xcrun + ["--find", "swiftc"], timeout=10).decode().strip()
        sdk = command(xcrun + ["--show-sdk-path"], timeout=10).decode().strip()
        sdk_version = command(xcrun + ["--show-sdk-version"], timeout=10).decode().strip()
        swift_version = command([compiler, "--version"], timeout=10).decode().strip()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"cannot resolve the selected Xcode/Command Line Tools toolchain: {error}") from error

    arch = platform.machine()
    target = f"{arch}-apple-macos13.0"
    worker = directory / "vtbench"
    # Fail explicitly if the chosen compiler or SDK cannot build the requested target.
    source = Path(__file__).with_name("vtbench.swift")
    command([compiler, "-O", "-sdk", sdk, "-target", target, "-module-cache-path",
             str(directory / "module-cache"), "-o", str(worker), str(source)], timeout=120)

    lib = ctypes.CDLL(None, use_errno=True)

    def sysctl(key):
        value = ctypes.create_string_buffer(256)
        size = ctypes.c_size_t(len(value))
        if lib.sysctlbyname(key.encode(), value, ctypes.byref(size), None, ctypes.c_size_t(0)):
            raise OSError(ctypes.get_errno(), f"cannot read host property {key}")
        return value.raw[:size.value]

    host = {
        "macos": version,
        "macos_build": command(["/usr/bin/sw_vers", "-buildVersion"], timeout=5).decode().strip(),
        "architecture": arch,
        "model": sysctl("hw.model").rstrip(b"\0").decode(),
        "processor": sysctl("machdep.cpu.brand_string").rstrip(b"\0").decode(),
        "memory_bytes": int.from_bytes(sysctl("hw.memsize"), sys.byteorder),
        "python": {"path": sys.executable, "version": platform.python_version()},
        "swift": {"path": compiler, "version": swift_version, "sdk": sdk, "sdk_version": sdk_version, "target": target},
    }
    return worker, host


def distribution(values):
    if not values:
        return None
    ordered = sorted(values)

    def percentile(fraction):
        index = (len(ordered) - 1) * fraction
        lower = math.floor(index)
        return ordered[lower] + (ordered[math.ceil(index)] - ordered[lower]) * (index - lower)

    return {"mean": mean(ordered), "p50": percentile(0.50), "p95": percentile(0.95),
            "p99": percentile(0.99), "max": ordered[-1]}


def burst(frames, seconds):
    window = round(seconds * 1e9)
    start, size, peak = 0, 0, None
    for frame in frames:
        time = frame["callback"]
        size += frame["bytes"]
        while frames[start]["callback"] < time - window:
            size -= frames[start]["bytes"]
            start += 1
        if time - frames[0]["callback"] >= window:
            rate = size * 8 / seconds / 1e6
            peak = rate if peak is None else max(peak, rate)
    return peak


def worker_report(output, args, workload):
    def integer(record, key):
        value = record[key]
        if type(value) is not int:
            raise ValueError(f"{key} must be an integer")
        return value

    try:
        raw = json.loads(output)
        setup_start, setup_end, start, end = (integer(raw, key) for key in ("setupStart", "setupEnd", "start", "end"))
        if not 0 <= setup_start <= setup_end <= start < end:
            raise ValueError("invalid run timestamps")
        frames = raw["frames"]
        if not isinstance(frames, list) or not isinstance(raw["properties"], dict):
            raise ValueError("expected frame rows and encoder properties")
        for name, prop in raw["properties"].items():
            if not isinstance(prop, dict) or ("value" in prop and not isinstance(prop["value"], str)):
                raise ValueError(f"invalid encoder property {name}")
            integer(prop, "readStatus")
        if args.ffmpeg is not None and not re.fullmatch(r"[0-9a-f]{64}", raw["streamSHA256"]):
            raise ValueError("invalid stream SHA-256")
        budget = args.warmup_frames + args.measured_frames
        display = workload == "display"
        if display:
            if len(frames) != budget:
                raise ValueError("display submissions do not match the frame budget")
            statuses = raw["displayStatuses"]
            if not isinstance(statuses, dict) or any(type(value) is not int or value < 0 for value in statuses.values()):
                raise ValueError("invalid display status counts")
        elif raw["pacingQoS"] != "userInteractive" or not 0 <= integer(raw, "late") <= args.measured_frames:
            raise ValueError("invalid synthetic scheduling report")
        marked_static = workload == "static" and args.ffmpeg is not None
        previous_slot, previous_submit = -1, setup_end
        for index, frame in enumerate(frames):
            slot, submit = (integer(frame, key) for key in ("slot", "submit"))
            if not previous_slot < slot < budget or (display and slot != index) or submit < previous_submit:
                raise ValueError(f"invalid, duplicate or out-of-order slot/timestamp at row {index}")
            previous_slot, previous_submit = slot, submit
            if display:
                sources = ("display",) if index == 0 else ("display", "repeat")
            elif workload == "static" and not marked_static and index > 0:
                sources = ("repeat",)
            else:
                sources = ("synthetic",)
            if frame["source"] not in sources:
                raise ValueError(f"unexpected frame source at slot {slot}")

            size = integer(frame, "bytes")
            parameters = [integer(frame, key) for key in ("sps", "pps", "inBandSPS", "inBandPPS")]
            dropped, idr = frame["dropped"], frame["idr"]
            if type(dropped) is not bool or type(idr) is not bool or min(size, *parameters) < 0:
                raise ValueError(f"invalid output fields at slot {slot}")
            call_status = integer(frame, "callStatus")
            callback_status = None
            if "callback" in frame:
                callback_status = integer(frame, "callbackStatus")
                if integer(frame, "callback") < submit:
                    raise ValueError(f"callback precedes submission at slot {slot}")
            elif "callbackStatus" in frame:
                raise ValueError(f"callback status without a callback at slot {slot}")
            if size:
                if size < 12 or call_status or callback_status != 0 or dropped:
                    raise ValueError(f"output bytes without successful encoding at slot {slot}")
            elif idr or any(parameters) or (callback_status == 0 and not dropped and not call_status):
                raise ValueError(f"missing or inconsistent output at slot {slot}")
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"inconsistent worker report: {error}") from error
    return raw


def summarize(raw, args):
    frames = raw["frames"]
    measured = [frame for frame in frames if frame["slot"] >= args.warmup_frames]
    encoded = sorted((frame for frame in measured if frame["bytes"]), key=lambda frame: frame["callback"])
    idrs = [frame for frame in encoded if frame["idr"]]
    first = min((frame["callback"] for frame in frames if frame["bytes"]), default=None)
    wall = (raw["end"] - raw["start"]) / 1e9
    statuses = raw.get("displayStatuses")
    return {
        "window_seconds": wall,
        "setup_ms": (raw["setupEnd"] - raw["setupStart"]) / 1e6,
        "first_output_after_setup_ms": None if first is None else (first - raw["setupEnd"]) / 1e6,
        "counts": {
            "submitted": len(measured),
            "encoded": len(encoded),
            "synthetic": sum(frame["source"] == "synthetic" for frame in measured),
            "fresh_display": sum(frame["source"] == "display" for frame in measured),
            "repeated": sum(frame["source"] == "repeat" for frame in measured),
            "missed_slots": args.measured_frames - len(measured) if args.display is None else None,
            "late_slots": raw.get("late"),
            "missed_warmup_slots": args.warmup_frames - (len(frames) - len(measured)) if args.display is None else None,
            "idle_display_samples": None if statuses is None else statuses.get("idle", 0),
            "skipped_display_samples": None if statuses is None else sum(
                count for status, count in statuses.items() if status != "idle"
            ),
            "without_output": len(measured) - len(encoded),
            "dropped": sum(frame["dropped"] for frame in measured),
            "encode_call_errors": sum(frame["callStatus"] != 0 for frame in measured),
            "callback_errors": sum(frame.get("callbackStatus", 0) != 0 for frame in measured),
            "without_callback": sum("callback" not in frame for frame in measured),
        },
        "submit_fps": len(measured) / wall,
        "encoded_fps": len(encoded) / wall,
        "bitrate_mbps": sum(frame["bytes"] for frame in encoded) * 8 / wall / 1e6,
        "peak_100ms_mbps": burst(encoded, 0.1),
        "peak_1s_mbps": burst(encoded, 1),
        "callback_latency_ms": distribution([(frame["callback"] - frame["submit"]) / 1e6 for frame in encoded]),
        "idr_bytes": distribution([frame["bytes"] for frame in idrs]),
        "idr_count": len(idrs),
        "parameter_sets": {
            "in_band_sps": sum(frame["inBandSPS"] for frame in encoded),
            "in_band_pps": sum(frame["inBandPPS"] for frame in encoded),
            "annex_b_sps": sum(frame["sps"] for frame in encoded),
            "annex_b_pps": sum(frame["pps"] for frame in encoded),
            "idrs_with_sps_and_pps": sum(frame["sps"] > 0 and frame["pps"] > 0 for frame in idrs),
        },
    }


def verify_access_units(stream, frames, expected_sha256):
    expected_bytes = sum(frame["bytes"] for frame in frames)
    actual_bytes = stream.stat().st_size
    if actual_bytes != expected_bytes:
        raise RuntimeError(f"stream length mismatch: {actual_bytes} bytes, expected {expected_bytes}")
    start_code = b"\0\0\0\1"
    invalid_escape = re.compile(rb"\x00\x00[\x00-\x02]|\x00\x00\x03[\x04-\xff]")
    digest = hashlib.sha256()
    with stream.open("rb") as source:
        for frame in frames:
            unit = source.read(frame["bytes"])
            leading, *nals = unit.split(start_code)
            if (len(unit) != frame["bytes"] or leading or not nals or nals[0] != b"\x09\xf0"
                    or any(len(nal) < 2 or nal[0] & 0x80 or invalid_escape.search(nal[1:]) for nal in nals)):
                raise RuntimeError(f"malformed Annex-B access unit at slot {frame['slot']}")
            types = [nal[0] & 31 for nal in nals]
            if (types.count(9) != 1 or any(not 1 <= nal <= 23 for nal in types)
                    or not (1 in types or 5 in types) or (5 in types) != frame["idr"]
                    or types.count(7) != frame["sps"] or types.count(8) != frame["pps"]):
                raise RuntimeError(f"access unit disagrees with worker record at slot {frame['slot']}")
            digest.update(unit)
        if source.read(1):
            raise RuntimeError("unexpected bytes after the final access unit")
    if digest.hexdigest() != expected_sha256:
        raise RuntimeError("stream SHA-256 disagrees with the bytes written by the worker")
    return actual_bytes


def verify_markers(pixels, frames):
    marker_width = 40
    if len(pixels) % marker_width:
        raise RuntimeError("incomplete decoded synthetic marker row")
    decoded = len(pixels) // marker_width
    if decoded != len(frames):
        raise RuntimeError(f"FFmpeg decoded {decoded} frames but VideoToolbox produced {len(frames)}")
    for index, frame in enumerate(frames):
        bits = [int(value >= 126) for value in pixels[index * marker_width:(index + 1) * marker_width]]
        if bits[:4] != [1, 0, 1, 0] or bits[-4:] != [0, 1, 0, 1]:
            raise RuntimeError(f"unreadable synthetic marker in decoded picture {index} (expected slot {frame['slot']})")
        slot = int("".join(map(str, bits[4:-4])), 2)
        if slot != frame["slot"]:
            raise RuntimeError(f"synthetic picture {index} has slot {slot}, expected {frame['slot']}")
    return decoded


def validate_stream(ffmpeg, stream, frames, trace_path, *, synthetic, expected_sha256):
    stream_bytes = verify_access_units(stream, frames, expected_sha256)
    base = [str(ffmpeg), "-nostdin", "-hide_banner", "-threads", "1", "-f", "h264", "-i", str(stream)]
    fields = {b"log2_max_frame_num_minus4": set(), b"max_num_ref_frames": set(),
              b"slice_type": set(), b"frame_num": set()}
    pattern = re.compile(rb"\b(log2_max_frame_num_minus4|max_num_ref_frames|slice_type|frame_num)\s+[01]+\s+=\s+(\d+)\s*$")
    with trace_path.open("w+b") as trace:
        command(base + ["-nostats", "-map", "0:v:0", "-c:v", "copy", "-bsf:v", "trace_headers", "-f", "null", "-"],
                timeout=120, stderr=trace)
        trace.seek(0)
        for line in trace:
            match = pattern.search(line)
            if match:
                fields[match[1]].add(int(match[2]))
    if not all(fields.values()):
        raise RuntimeError("FFmpeg trace did not report the expected H.264 SPS and slice fields")

    decode_args = (base[:3] + ["-v", "error", "-xerror", "-err_detect", "explode"] + base[3:]
                   + ["-map", "0:v:0", "-fps_mode", "passthrough", "-threads", "1"])
    if synthetic:
        pixels = command(decode_args + ["-filter_threads", "1", "-vf",
                                        "crop=1280:32:0:16,scale=40:1:flags=area,format=gray",
                                        "-f", "rawvideo", "-"], timeout=300)
        decoded = verify_markers(pixels, frames)
    else:
        hashes = command(decode_args + ["-f", "framehash", "-"], timeout=300)
        decoded = sum(bool(line.strip()) and not line.startswith(b"#") for line in hashes.splitlines())
        if decoded != len(frames):
            raise RuntimeError(f"FFmpeg decoded {decoded} frames but VideoToolbox produced {len(frames)}")
    return {
        "decoded_frames_including_warmup": decoded,
        "verified_access_units": len(frames),
        "verified_stream_bytes": stream_bytes,
        "verified_synthetic_markers": decoded if synthetic else None,
        "frame_num_width_bits": sorted(value + 4 for value in fields[b"log2_max_frame_num_minus4"]),
        "maximum_frame_num_observed": max(fields[b"frame_num"]),
        "sps_max_reference_frames": sorted(fields[b"max_num_ref_frames"]),
        "b_slices_present": any(value % 5 == 1 for value in fields[b"slice_type"]),
    }


def print_run(pair, mode, summary, encoder):
    counts = summary["counts"]
    latency = summary["callback_latency_ms"]
    callback = f"{latency['p50']:.2f}/{latency['p99']:.2f} ms" if latency else "unavailable"
    identifier = encoder.get("EncoderID", {}).get("value", "unreported")
    hardware = encoder.get("UsingHardwareAcceleratedVideoEncoder", {}).get("value", "unreported")
    if counts["missed_slots"] is not None:
        input_status = (f"{counts['missed_slots']} missed/{counts['late_slots']} late measured slots, "
                        f"{counts['missed_warmup_slots']} missed warm-up slots")
    else:
        input_status = (f"{counts['fresh_display']} fresh display, {counts['idle_display_samples']} idle/"
                        f"{counts['skipped_display_samples']} skipped samples")
    print(f"{pair:2} {mode:11} {identifier} hw={hardware} | "
          f"{counts['encoded']}/{counts['submitted']} encoded/submitted "
          f"({input_status}, {counts['repeated']} repeats) | "
          f"{counts['dropped']} dropped, {counts['encode_call_errors']}/{counts['callback_errors']} call/callback errors, "
          f"{counts['without_callback']} without callback | "
          f"{summary['encoded_fps']:.1f} fps, {summary['bitrate_mbps']:.2f} Mbit/s | "
          f"callback p50/p99 {callback} | setup {summary['setup_ms']:.0f} ms", file=sys.stderr)


def run(args, directory):
    ffmpeg_info = None
    if args.ffmpeg is not None:
        version = command([str(args.ffmpeg), "-version"], timeout=10).decode().splitlines()
        if not version or not version[0].startswith("ffmpeg version "):
            raise RuntimeError("--ffmpeg does not identify itself as FFmpeg")
        digest = hashlib.sha256()
        with args.ffmpeg.open("rb") as binary:
            for chunk in iter(lambda: binary.read(1024 * 1024), b""):
                digest.update(chunk)
        ffmpeg_info = {"path": str(args.ffmpeg), "version": version[0], "sha256": digest.hexdigest()}
    worker, host = build(directory)
    workload = "display" if args.display is not None else args.workload or "moving"
    print(f"{host['processor']} | {host['architecture']} | macOS {host['macos']} ({host['macos_build']}) | "
          f"{workload} at {args.fps} fps target", file=sys.stderr)
    modes = ("normal", "low-latency")
    runs = []
    for pair in range(1, args.repeats + 1):
        validation_inputs = []
        for mode in modes if pair % 2 else reversed(modes):
            stream = directory / f"{pair}-{mode}.h264"
            if args.ffmpeg is not None:
                stream.touch()
            budget_seconds = (args.warmup_frames + args.measured_frames) / args.fps
            output = command(
                [str(worker), str(args.fps), str(args.bitrate), str(args.warmup_frames),
                 str(args.measured_frames), mode, workload, str(args.display or 0),
                 str(stream) if args.ffmpeg is not None else ""],
                timeout=budget_seconds * (3 if workload == "display" else 1) + 30,
            )
            try:
                raw = worker_report(output, args, workload)
            except RuntimeError as error:
                raise RuntimeError(f"{mode} pair {pair}: {error}") from error
            summary = summarize(raw, args)
            print_run(pair, mode, summary, raw["properties"])
            if not summary["counts"]["encoded"]:
                raise RuntimeError(f"{mode} emitted no frames in the measured window")
            result = {"pair": pair, "mode": mode, "encoder_properties": raw["properties"],
                      "summary": summary, "validation": None}
            if workload == "display":
                result["display"] = {"size_points": raw.get("displayDimensions"),
                                     "nominal_refresh_hz": raw.get("nominalDisplayHz") or None,
                                     "sample_status_counts": raw["displayStatuses"]}
            else:
                result["pacing_qos"] = raw["pacingQoS"]
            if args.frame_data:
                result["frame_data"] = {key: raw[key] for key in ("setupStart", "setupEnd", "start", "end", "frames")}
            if args.ffmpeg is not None:
                encoded = [frame for frame in raw["frames"] if frame["bytes"]]
                result["output_frames_including_warmup"] = len(encoded)
                validation_inputs.append((result, stream, encoded, raw["streamSHA256"]))
            runs.append(result)
        # Keep decoding outside timed pairs.
        for result, stream, frames, digest in validation_inputs:
            trace = directory / "headers.log"
            try:
                result["validation"] = validate_stream(
                    args.ffmpeg, stream, frames, trace, synthetic=workload != "display", expected_sha256=digest
                )
            finally:
                stream.unlink(missing_ok=True)
                trace.unlink(missing_ok=True)
    return {
        "schema_version": 2, "host": host, "ffmpeg": ffmpeg_info,
        "settings": {
            "fps": args.fps, "size": [1920, 1080], "workload": workload, "display_index": args.display,
            "bitrate_bps": args.bitrate, "warmup_seconds_requested": float(args.warmup),
            "duration_seconds_requested": float(args.duration), "warmup_frames": args.warmup_frames,
            "measured_frames": args.measured_frames, "pairs": args.repeats,
            "static_buffer_reuse": (args.ffmpeg is None) if workload == "static" else None,
        },
        "runs": runs,
    }


class Cancelled(Exception):
    pass


def cancel(signum, _frame):
    global _pending_cancel
    # A second signal must not interrupt child reaping or removal of the temporary directory.
    for sig in CANCEL_SIGNALS:
        signal.signal(sig, signal.SIG_IGN)
    if _starting_tool:
        # Raising inside Popen can leave a started group without an owned handle.
        _pending_cancel = signum
        return
    raise Cancelled(signum)


def main():
    args = arguments()
    for sig in CANCEL_SIGNALS:
        signal.signal(sig, cancel)
    try:
        with tempfile.TemporaryDirectory(prefix="vtbench-") as temp:
            os.environ["TMPDIR"] = temp
            result = run(args, Path(temp))
        print(json.dumps(result, indent=2, allow_nan=False))
    except Cancelled as error:
        print("bench-vt: cancelled", file=sys.stderr)
        return 128 + error.args[0]
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"bench-vt: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

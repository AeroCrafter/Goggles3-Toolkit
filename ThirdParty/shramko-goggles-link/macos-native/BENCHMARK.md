# Compare VideoToolbox encoder modes on macOS

`bench-vt.py` runs a matched normal and low-latency H.264 comparison. It defaults to deterministic synthetic input, works without Screen Recording permission, and measures the Mac encoder only. `bench.sh` remains the quick sweep of capture-helper presets on a real desktop.

## Run it

Use macOS 13 or later, Python 3.9 or later, and Swift 5.7 or later with the macOS SDK selected by Xcode or Command Line Tools. The script builds a temporary worker with the selected compiler and SDK. It requires no Python packages and does not download tools. Run from the repository root.

```sh
# Short synthetic smoke test
python3 macos-native/bench-vt.py --fps 50 --warmup 0.1 --duration 0.3 > smoke.json

# Main synthetic comparison, five pairs at each target
for fps in 50 60 100; do
  python3 macos-native/bench-vt.py --fps "$fps" --warmup 3 --duration 20 --repeats 5 \
    > "moving-${fps}.json" || break
done

# Inspect H.264 headers and independently count decoded pictures
python3 macos-native/bench-vt.py --fps 100 --workload detail --warmup 0 --duration 6 \
  --ffmpeg "/path/to/FFmpeg tools/ffmpeg" > detail-validated.json

# Optional real display capture. Run from a terminal with Screen Recording permission.
python3 macos-native/bench-vt.py --display 0 --fps 60 --warmup 3 --duration 15 > display-60.json
```

`--workload` selects a seeded moving texture (`moving`, the default), a still scene (`static`), cuts every 30 frames (`cuts`), or finer moving detail (`detail`). All synthetic workloads use the same 1080p NV12 generator in both modes. Static timing resubmits the same pixel buffer. With `--workload static --ffmpeg`, each buffer has the same scene and its own slot marker. JSON reports whether static buffer reuse was active. Use a run without FFmpeg for static repeat timing.

`--display` selects a zero-based index sorted by macOS display ID. Use the same screen, refresh setting and repeatable content for both modes. The display's refresh rate limits how many new frames it can supply. ScreenCaptureKit supplies 1080p frames, and the benchmark may resubmit the last complete frame after two target intervals without a submission.

The script prints a compact per-run summary to stderr and one versioned JSON document to stdout after all runs finish. `--frame-data` includes per-submission timing, byte and status records. It does not include pixels. By default, encoded pictures are discarded in memory. Adding `--ffmpeg` temporarily writes encoded pictures to an owner-only temporary directory, including display content if combined with `--display`. The script deletes those files after validation and cleans up the temporary directory and child processes on success, failure, Ctrl+C, TERM or HUP. Forced termination of the driver with SIGKILL or a power loss can leave temporary files.

`--ffmpeg` takes an explicit path to FFmpeg 5.1 or later with an H.264 decoder, `trace_headers`, `framehash` and the crop and scale filters. The decoder uses `-fps_mode passthrough` so FFmpeg does not duplicate or drop pictures to match a constant rate. The report records the resolved path, version and SHA-256. After each pair, the checker compares the stream length, access unit boundaries and SHA-256 with the worker's records before launching FFmpeg. Independent header and strict decode checks include the SPS-signalled `frame_num` width and maximum reference frames, the largest observed `frame_num`, whether B slices occur, and the decoded picture count including warm-up. If the encoder emits a truncated final access unit and the worker records and hashes those same bytes, FFmpeg may still return a picture with the expected marker or count. Validation can miss that encoder-originated truncation.

Synthetic validation reads the slot marker from each decoded picture and compares the full sequence with the successful submissions. Skipped slots and encoder failures therefore leave expected gaps, while missing, duplicated or reordered pictures fail validation. The marker verifies picture identity and order, with pixel-quality assessment outside its scope. Real display frames carry no embedded markers. Display validation checks stream integrity, headers and decoded picture count, with frame identity unavailable. Keep synthetic timing runs separate from FFmpeg checks to avoid stream write and checksum work in the encoder callback. Leave `--ffmpeg` off to keep display content off disk.

JSON records the host model, processor, memory, OS build, architecture, compiler and SDK. Review local tool paths in JSON before sharing it.

## Read the results

- Each pair uses the same requested settings with only VideoToolbox's low-latency rate-control flag changed. Pairs alternate normal first and low-latency first. The benchmark requests 1080p High profile, 40 Mbit/s by default, real-time encoding, no reordering, one reference buffer, a one-second GOP cap and a forced keyframe every target-fps submissions. The property report includes set/read status and values, including encoder ID and hardware acceleration read-back. An absent hardware value leaves hardware acceleration unconfirmed. An unsupported session or required property fails explicitly. Reference-buffer count and maximum frame delay are advisory and can be rejected by the encoder.
- Warm-up and duration round independently to target-fps frame budgets. Synthetic input uses absolute deadlines on a dedicated thread. At pacing-loop entry, `qos_class_self()` reports the thread's requested QoS, which the worker checks for user-interactive. This read-back cannot establish effective scheduling priority or detect policy clamps. Late and missed slots report observed deadline behavior. A slot missed by a full period is skipped, and a wake more than half a period late within the slot is counted separately. The summary reports missed warm-up slots separately from measured missed and late slots. The measured denominator is the fixed scheduled synthetic window. Display capture counts submitted frames and divides by elapsed time from the first measured submission to just after the last, spanning roughly one fewer interval than the frame count. A requested 15 seconds can take longer if capture runs below target. Idle callbacks have their own counter. Other non-complete or invalid callbacks count as skipped samples, with the statuses listed in JSON. These counters cover callbacks delivered by ScreenCaptureKit. Repeats count separately from new display frames.
- Encoder latency is time from immediately before submission to callback entry for encoded pictures. Latency percentiles use linear interpolation. Start-up reports session create + set properties + prepare and, separately, elapsed time from preparation to first encoded callback. The latter includes a 20 ms lead-in for synthetic input. The first session after the build can have a colder start than later sessions. Measured metrics exclude warm-up submissions. Start-up and independent stream validation include them. Output after drain is attributed to its original submission. Drop flags and successful callbacks with no sample count as drops. Encode call errors, callback errors and missing callbacks have separate counters and may overlap drops. JSON counts submissions without output once each. Inconsistent worker records fail with a diagnostic before a result is reported.
- Bitrate counts Annex-B bytes, including AUD and format-description SPS/PPS added on sync samples. The JSON separates in-band parameter sets observed in the encoder payload from those the benchmark inserts in Annex-B. IDRs are identified by their NAL type. IDR sizes are whole access units in bytes. Burst peaks use inclusive trailing 100 ms and 1 s windows by callback time and start after one full window of observed output. Empty distributions or insufficient output for a burst window appear as JSON null.

Encoder callback latency covers neither the capture-to-display pipeline nor glass-to-glass latency. The benchmark runs entirely on macOS and does not establish goggles playback or compatibility. Close other heavy workloads before comparing results, and use separate short validation runs if you want to avoid FFmpeg work between timing pairs.

## Method and provenance

This is the matched A/B from the PR #11 VideoToolbox benchmark, with the same synthetic texture, moving frame marker, host-clock PTS, encoder property requests and pacing QoS. This version skips stale synthetic slots, uses a fixed synthetic rate denominator, and identifies IDRs by NAL type. Optional validation includes both stream integrity and decoded synthetic marker read-back. It reports one row per run in JSON. The helper preset sweeps, host resource sampling, quality scoring and bitstream rewriting are outside its scope. See the [published comparison](https://github.com/AndriiShramko/shramko-goggles-link/pull/11#issuecomment-7332220481).

The tool is part of Shramko Goggles Link under [AGPL-3.0-or-later](../LICENSE).

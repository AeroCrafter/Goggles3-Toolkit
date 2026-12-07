# Lane t3-d-feedback, stage d1.2: `timeline.py` and the foreground sampler

Branch `t3-d-feedback-d12` (worktree `C:/dev/ggl-wt/t3-d12`), cut from the lane at `bc0724f`. Lane file:
`docs/wip/train-plan/t3-d-feedback.md` (stage d1, deviation 3, ADV-19 B2, lead decision 4). Stage d1 is cut in
three: d1.1 `orchestrator/feedback.py` (other worker, `C:/dev/ggl-wt/t3-d`), d1.2 here, d1.3 launcher wiring.

## Status

- [x] 1. `eyepiece-pc/timeline.py` + `tests/test_timeline.py` (11 passed; NEG OK against bc0724f, module absent),
  corpus `tests/data/feedback/timeline-run.txt`, `timeline-360.txt` (synthetic excerpts of the 2026-12-04 logs
  `live76b`, `live360w`; no user name, no serial). Ruff clean. Checked by hand on two real logs (b2: one capture
  restart found; p1: five web360 events).
- [x] 2. `orchestrator/foreground.py` + `tests/test_foreground_sampler.py` (19 passed; NEG OK against bc0724f,
  module absent). Privacy proof: `test_sampler_writes_no_file_and_calls_no_logger` (spy on `open`, `io.open`,
  `os.open`, `logging.Logger._log`, stdout/stderr while the thread runs: zero calls) with its control
  `test_privacy_spy_catches_a_leak` (a leaking probe IS caught), plus a source scan (no `logging`, `open(`,
  `print(`, `.write(`, `GetWindowText`). One real sample on this PC: `claude.exe`, fullscreen False,
  `1920x1080@60`, GPU 42 C, load 5 %. Ruff clean.

LEFT for d1.1/d1.3 (not this stage): wiring in the launcher (start the sampler after the picture is confirmed,
`stop()` before the exit offer), G4 consent group never pre-ticked, spec hiddenimports for `timeline` and
`foreground`, logging every non-stats `on_stats` line (see below).

## Contract for d1.1 and d1.3

### timeline (`eyepiece-pc/timeline.py`, `import timeline`; only `re` imported, no I/O)

- `timeline.build(lines, period_s=timeline.LOGGED_PERIOD_S) -> dict`. `lines`: iterable of str (bytes are decoded,
  other types skipped) or one str. Never raises.
- Returns `{'intervals': [row], 'events': [event], 'summary': summary, 'skipped': int}`.
  - row (one per stats line): `i, t_s, avg_fps, mbit, keys, late_dropped, shown, dropped, decode_us, send_fps,
    lat_p50_ms, lat_p95_ms, shown_fps, paused (str 'False'|'True'|'health'|'idle'), health (str|None),
    player360 (None|'playing'|'paused'|'end'), shown_growth (int), counter_reset (bool)`.
  - event: `{'i': index of the next stats row, 't_s': float, 'kind': str, 'text': str (<=160 chars)}`; kinds:
    `picture_stopped, retry, picture_back, capture_restart, capture_ended, step, restart, encoder_next,
    session360_stopped, picture_confirmed, connection, web360, mark ('user mark HH:MM:SS'), pause, resume,
    player360`.
  - summary: `stats_lines, period_s, duration_s, send_fps_mean, send_fps_min, shown_growth_total, dropped_last,
    late_dropped_last, restarts (restart + capture_restart), picture_stopped, picture_back, pauses, marks,
    longest_no_shown_s, longest_no_shown_at_s (None if none), events_by_kind {kind: n}`.
- `timeline.render(tl, max_rows=120) -> str`: first line `picture timeline: ...`, then rows and events in order;
  over `max_rows` the middle rows are cut (`  ...`), rows next to an event stay.
- `timeline.parse_stats(line) -> dict | None` (the row fields above without `i, t_s, shown_growth, counter_reset`).
- Facts d1.3 must know: run log lines have no clock; the launcher's `on_stats` logs only one stats line in ten
  (`state['n'] % 10 == 1`), so `t_s` is approximate (30 s per logged line, `period_s=3.0` for the full stream).
  The same rule also drops 9 of 10 EVENT lines that come through `on_stats` (`picture stopped:`, restarts,
  step-downs): request for d1.3: log every `on_stats` line that does not contain `fps avg`, else the timeline
  misses them. Event text is raw log text (the 360 file name is dropped); the bundle sanitises the rendered text
  like any log text. Once the launcher imports `timeline`/`foreground`, `packaging/ShramkoGogglesLink-Setup.spec`
  hiddenimports need them (`tests/test_spec_hiddenimports.py`).

### sampler (`orchestrator/foreground.py`)

- `foreground.Sampler(period_s=3.0, size=200, probes=None, clock=time.monotonic)`; `start()` (daemon thread
  `shramko-foreground`, no-op while running), `stop(timeout=1.0) -> bool` (True when the thread ended; returns
  within `timeout` even if a probe hangs), `snapshot() -> list[dict]` (copies, oldest first, never waits for a
  probe), `sample_once() -> dict` (never raises).
- Sample: `{'t_s': float|None (since construction), 'exe': str ('' unknown; base name matching
  `[A-Za-z0-9._ -]{1,64}\.exe`, never a path or title), 'fullscreen': bool|None, 'mode': str ('2560x1440@144',
  '' unknown), 'gpu_temp_c': int|None (hottest NVIDIA), 'gpu_load_pct': int|None (busiest NVIDIA)}`.
- `foreground.summarise(samples) -> {'samples', 'exe_counts' {name: n}, 'fullscreen_share' 0..1|None, 'modes'
  [distinct], 'gpu_temp_max_c', 'gpu_load_max_pct'}`. `exe_counts`, `fullscreen_share` and every sample's `exe`
  and `fullscreen` go ONLY into G4 (never pre-ticked, never into `log_only` or the run log); `modes` and the GPU
  fields are technical (G2). The sampler itself writes nothing anywhere.
- Helpers: `foreground.exe_base(path)`, `foreground.mode_text((w, h, hz))`, `foreground.default_probes(platform)`
  (non-Windows: both probes return `{}`). GPU through `gpu_probe.gpu_temps()` and `gpu_probe._nvml_dll()` (load
  by `nvmlDeviceGetUtilizationRates`); display mode through `gpu_probe._mode(<monitor device of the window in
  front>)`. Fullscreen = the window rect covers its monitor rect (the desktop itself also counts: exe
  `explorer.exe`).

## Cost notes

- d1.2 (about 22 replies): most turns went to finding where the stats line reaches the run log (one line in ten
  through `on_stats`, no clock on log lines) and to the `.log` gitignore of the corpus; a line in
  `docs/agent-map.md` "run log: which sender lines are logged, how often" would have saved two reads.

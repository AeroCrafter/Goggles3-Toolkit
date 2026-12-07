# Lane t2-u-libusb0: Goggles 3 on DJI's `libusb0_device` driver are not found

Train T2 (1.4.0). Branch `t2-u-libusb0`, worktree `C:/dev/ggl-wt/t2-u`, base `dd3dda9` (`train-2`).
Brief: `C:/dev/ggl-wt/review-t2/brief16-usb.md`. Read first: `00-common.md` "## Device-safety rules", this file.

## Goal

The program reaches Goggles 3 through the DJI `libusb0_device` driver that is already installed (DJI Assistant 2
users), with no one-time USB setup and no Windows administrator prompt.

## Facts (03.12.2026)

- One DJI device on USB: Goggles 3 (`zv902`), normal mode, bus name `Goggles3-<serial>` (serial never in the repo).
  Parent `USB\VID_2CA3&PID_0020\5&1F10FE4B&0&1`; children MI_03..MI_07 on service `libusb0_device`, status OK.
- 16:08 the launcher of `dd3dda9` logged `libusb0_device.dll: no goggles interface found (5 device node(s))` and
  asked for the USB setup (admin prompt). Evidence: `U:/Temp/goggles-video/train-2/live/short/`.
- Diagnostic scripts and output: `U:/Temp/goggles-video/train-2/usb-diag/`.

## Device safety

Invariants of the fix (brief, section "Device-safety invariants"): device chosen by PnP bus name only; service
mode only for a device identified as `zv902`; no libusb0 node of possibly another DJI device gets a link
(`strict` stays strict); every refusal before the goggles are touched; no driver change, no admin rights.
USB reads only under `C:/dev/.goggles-lock`, read-only, at most the identity request of `Goggles.detect()`.

## Stages

| # | What | Ready when |
|---|---|---|
| 1 | Diagnosis, fix in `orchestrator/goggles_usb.py`, tests on a fake libusb0 backend, NEG vs `dd3dda9`, one read-only live proof | Cause with observed values below; tests pass; `NEG OK`; proof prints `zv902` |

## Cause (observed 03.12.2026, read-only, under the lock)

Evidence: `usb-diag/diag1_enum.{py,txt}`, `usb-diag/diag2_ident.{py,txt}`. PnP: `pick_device` -> bus name
`Goggles3-<serial>`, verdict `zv902`, one DJI device (so `strict` = False). `libusb0_device.dll` loads, layout
`dji`, 5 nodes `\\.\libusb0-0006..0010--0x2ca3-0x0020`, one per bulk interface 3..7, class ff/43/01, endpoints
3:0x03/0x84, 4:0x04/0x85 (= wanted), 5:0x05/0x86, 6:0x06/0x87, 7:0x07/0x88. The device descriptor of each node
(also when read from the device by GET_DESCRIPTOR) has iProduct = 11..15 = the interface string
`BULK Interface`; `_product_of` therefore returns `BULK Interface` != bus name, and since the string is non-empty
`_libusb0_links` skipped every node -> `no goggles interface found (5 device node(s))`. The string table of the
device is still reachable through every node: 1 `DJI`, 2 `Goggles3-<serial>` (the real product = PnP bus name),
3 `<serial>`, 4 `rndis,mass_storage,bulk,acm`, 5/6 RNDIS strings. The DJI `location` field is
`0000.0014.0000.001.000...` on all five nodes (not a PnP instance id). The DLL reaches the node: no admin needed.

## Fix

`_node_bus_name` (goggles_usb.py): a node matches when the device behind it reports the chosen PnP bus name in
full as one of its string descriptors 1..15 (iProduct first). Exact, case-insensitive; never the serial, never
"the only node". `strict` unchanged in meaning: a node that does not report the bus name gets no link. One DJI
device: a node with no readable string at all is still accepted as before (pre-existing rule, not widened); a
node that reports strings but not the bus name is now skipped (also when iProduct = 0).
Proof for invariant 3 (second device arriving between PnP and enumeration): its nodes report its own product
(`e3t-<serial>` for Integra, shared serial does not matter) and are skipped; tests
`test_node_of_another_device_gives_no_link`, `test_late_second_device_nodes_are_skipped`.

## Status

- [x] 1a Diagnosis (cause with observed values)
- [x] 1b Fix + tests (`tests/test_libusb0_device.py`, 6 tests; with `test_device_profiles.py` 22 passed) +
  NEG OK vs `dd3dda9` (3 of 6 fail on old code), ruff clean
- [x] 1c Live read-only proof: `usb-diag/proof_open_identity.{py,txt}` with fe76d69: driver
  `libusb0_device.dll (dji layout)`, 5 nodes, one link `iface 4` 0x04/0x85, identity reply model code `zv902`.
  `detect()` itself was NOT called: on a link PnP already marks `zv902` it skips the identity request and sends
  the 28-packet version handshake, beyond the brief's limit; the script ran detect's identity step
  (`_drain` + `_classify`) with the PnP mark cleared. Launcher unchanged (its NoDriver path is not involved now).
- [x] 1d FAQ fact paragraph (below)

### Fix round 1 (review `review-t2/t2u-r1-review.md`, HOLD) — done, commit 89d78d6 + this one

- [x] F1 (major): `Libusb0Link.bus_proven` (since fix r2: class default True); `_libusb0_links` sets it
  per node explicitly, True only when `_node_bus_name` is True; `_mark` gives `zv902` only to a proven link
  (WinUSB links have no such attribute, libusb-1.0 `Link1` links get the class default True: both keep the
  mark); `_classify` does not trust a `zv902` mark on an unproven link, so
  `detect()`/`enable()` send it `00/ff` first and refuse a non-`zv902` answer. Tests (ported adversary F1 x2,
  enable variant, Q3 evidence) in `tests/test_libusb0_device.py`.
- [x] F2 (minor): scan bounded: `STRING_MS` 200 ms per request (node `default_timeout`, restored after),
  first timeout ends the node (result None = unknown), `NODE_SCAN_S` 1 s per node, `SCAN_S` 3 s per
  `_libusb0_links` call (worst case about 3 s per `open` instead of ~80 s per device); order iProduct, 2, then
  the rest, so the Goggles 3 match on the 2nd request. A cut-short scan gives None: one DJI device ->
  accepted unproven (identity first), two -> skipped.
- [x] Cleanups: `_product_of` removed (no caller); `_open_windows` docstring names the real rule.
- [x] Tests: lane 13 + adversary r1 3 + `test_device_profiles.py` = 32 passed; ruff clean; NEG OK vs
  `ab57ae8` (6 F1/F2 tests fail on old code).
- [x] Live read-only proof 2 (`usb-diag/proof2_open_identity.{py,txt}`, code 89d78d6, under the lock, identity
  only): `open` 0.062 s, driver `libusb0_device.dll (dji layout)`, one link iface 4 0x04/0x85,
  `bus_proven=True`, mark `zv902`; identity reply `zv902`.
- Not verified: F1/F2 with a real second DJI device or a device whose strings time out (fakes only); the
  exact error text libusb0_device.dll gives on a string timeout (matched by USBTimeoutError, errno 60/110 or
  "timeout" in the message; any other error just skips that index and the time caps still hold).

### Fix round 2 (review `review-t2/t2u-r2-review.md`, HOLD) — done

- [x] R2-1 (major): `bus_proven = True` is now the class default of `Libusb0Link` (no longer set False in
  `__init__`), so `Link1` of `_open_libusb1` (Linux / macOS) keeps the descriptor `zv902` mark and
  `_classify` sends it nothing; only `_libusb0_links` (Windows libusb0 nodes) sets it per node
  (`hit is True`). WinUSB unchanged. Tests: adversary r2 x2 ported, plus `detect()` on the libusb-1.0 path
  and on the WinUSB path write exactly `enable_plan()['handshake']` in order, no identity request.
- [x] Minor (shared 3 s cap): `FIRST_REQUESTS = 2`: no time limit (per node or `SCAN_S`) ever stops a
  node's first two requests (iProduct, then index 2). Worst case of one scan, each request bounded by
  `STRING_MS` 0.2 s: `SCAN_S + STRING_MS + nodes x 2 x STRING_MS` = 3 + 0.2 + 5 x 0.4 = **5.2 s** with one
  DJI device (5 nodes), 3 + 0.2 + 10 x 0.4 = **7.2 s** with Goggles 3 + Integra (10 nodes); a node whose
  strings time out costs one request (0.2 s). Test: the other device's slow nodes come first and use up the
  cap; the Goggles 3 node still matches (old code: NoDriver). `test_string_scan_has_a_total_cap` now pins
  the exact new counts (4, 4, 4, 2, 2 requests at 0.25 s each = 4.0 s).
- [x] Minor (lane file sentence): F1 line above now says what the code does.
- [x] Tests: lane 18 + `test_device_profiles.py` + adversary r1 3 + adversary r2 2 = 39 passed; ruff clean;
  NEG OK vs `4b2f621` (5 tests fail on old code: 3 R2-1 libusb-1.0, 2 cap; the WinUSB test passes on old
  code too, as it should: that path did not change).
- [x] Live read-only proof 3 (`usb-diag/proof3_open_identity.{py,txt}`, code f19266f, under the lock, identity
  only, no `enable()`): `open` 0.062 s, `libusb0_device.dll (dji layout)`, one link iface 4 0x04/0x85,
  `bus_proven=True`, mark `zv902`; identity reply `zv902`.
- Not verified: the libusb-1.0 path on real Linux / macOS (fakes only; its packets equal those of `ab57ae8`
  by test); the cap fix with a real slow second DJI device; the WinUSB test runs on Windows only (skipif).

### Follow-up request to the launcher's owner (review F3, not in this lane)

`shramko_goggles_link.py` 1013-1042: when the control interface MI_04 already has a working `libusb0`
driver (service `libusb0*`, no problem code) and the refusal is the strict bus-name ambiguity (two DJI
devices on USB, the chosen device's strings not readable), the launcher must NOT offer the WinUSB setup;
it tells the user to unplug or switch off the other DJI device and try again. Lane t5-a owns nearby code.

## FAQ fact (Goggles 3 + Integra on one PC)

After this fix the Goggles 3 on DJI's `libusb0_device` driver are matched by the product string the device
reports (`Goggles3-<serial>`), not by serial or instance id, so a new device node that Windows creates because
both devices share a serial is reached without the USB setup as long as Windows puts `libusb0_device` on it
(it did on 03.12.2026: the new node `5&1F10FE4B&0&1` got it with no action). With both devices on USB the match
is strict and the Integra's nodes (`e3t-<serial>`) are skipped (fake-backend tests; NOT verified live, the
Integra was not on USB). The setup request still comes in these cases: (a) a PC without DJI's driver, where our
WinUSB setup is bound per node instance id, so a new node that Windows creates for the Goggles 3 (shared serial
with the Integra) has no driver and the launcher asks again (code reading of `shramko_goggles_link.py`
1013-1042, not tested live); (b) two DJI devices on USB and the Goggles 3 nodes return no readable string
(strict refuses -> `NoDriver` -> the launcher offers the WinUSB setup on the MI_04 node although it is on
libusb0; not observed, code reading only); (c) the control interface still without a driver (problem code).

## Cost notes

- 03.12.2026 stage 1: 14 replies. Most turns: two lock runs for diagnosis (first failed on `python -I`, which
  hides the user-site pyusb). Cheaper: a ready `usb-diag` locked-run helper and a note that diag scripts need
  pyusb from the user site (no `-I`).
- 03.12.2026 fix r1: 14 replies. Most turns: reading the brief chain (fix brief -> t2-fix -> lane brief ->
  findings -> adversary tests) before the code. Cheaper: a fix brief that quotes the rules inline; the
  `locked.sh` helper from stage 1 made the live proof one command.
- 03.12.2026 fix r2: 15 replies. Most turns: reading the brief chain and the code slices; one test re-run
  because 0.3 s steps on a fake clock rounded under the 3 s cap (use binary-exact steps like 0.25 s).
  Cheaper: fake-clock tests with exact steps from the start.

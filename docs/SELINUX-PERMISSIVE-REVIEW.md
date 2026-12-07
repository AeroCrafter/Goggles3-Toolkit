# Review: SELinux-permissive + LD_PRELOAD respawn route (2026-12-08)

This is the viable route after confirming the system-rc flash is blocked:
`adb disable-verity` is ignored by the G3 bootloader (after a real power-cycle
`ro.boot.veritymode` stays `enforcing`, `/system` stays dm-0 ro), and ptrace is
denied while enforcing.

## The route

1. `tools/device/selinux_permissive.py` writes the kernel `selinux_state.enforcing`
   byte to 0 through `/dev/mem`, after scanning for the fw1600 structure and
   requiring exactly one candidate.  It is **temporary**: a power-cycle restores
   enforcing.  `--dry-run` only discovers; `--restore` writes 1 back.
2. `tools/device/odji_inject.sh` stops the init `dji_glasses` service, then
   respawns the **same stock binary** `/system/bin/dji_glasses -g -f` from the
   su/root shell with `LD_PRELOAD=libodji_loader.so mod_display_hook.so` and
   `ODJI_MODS_DIR=/data/local/tmp/odji/mods` in a crash-limited loop.
3. With permissive, the manually started stock UI process:
   - initialises display/DSP normally (enforcing made this fail),
   - can read `/dev/input` from the su domain (physical 5D/BACK work),
   - loads the existing mods in the same process (analog-switch / sdr-view /
     analog-menu / input-guard / display-hook),
   so the stock `Status → Switch → Select aircraft` list can gain the ANALOG
   row and the overlay/menu become visible — without touching `/system` or any
   partition.

## Script checks / fixes

- `selinux_permissive.py` now honours `ADB` env (`os.environ.get("ADB","adb")`)
  so the App can point it at its bundled adb.  The discovery is structurally
  verified (byte pattern + kernel pointers) and refuses unless exactly one
  candidate matches; it reads the 32-bit word and expects
  `0x01000100` (enforcing) / `0x01000000` (permissive) before writing
  `addr+1`.  It verifies the readback and `getenforce`.
- Risk: `/dev/mem` kernel write.  The fw1600 layout is matched by structure and
  uniqueness; a wrong write could crash/panic the kernel.  Always run
  `--dry-run` first; a power-cycle restores enforcing.  This is temporary and
  does not persist.
- `odji_inject.sh` stops the service and owns the UI lifetime; the App's
  "restore" must `setprop dji.glasses_service 1` (and kill the inject loop) to
  get the init UI back.  The crash loop is capped at 5/120 s.

## App integration plan

- Add "原厂 UI 注入（permissive）" to the analog panel:
  1. run `selinux_permissive.py --dry-run`, show the candidate/word;
  2. require an explicit user confirmation (kernel memory write);
  3. run the script (no `--dry-run`), then push/run `odji_inject.sh`;
  4. push the payload/flags to `/data/local/tmp/odji` (already the App's path),
     set `analog-switch-on`/`analog-on` as needed;
  5. verify via `mod_display_hook` `capture-on` (pull `capture.argb`) and the
     LiveView (when USB/RNDIS is available).
- Restore: kill the inject loop, `setprop dji.glasses_service 1`, optionally
  `selinux_permissive.py --restore`; a power-cycle also restores enforcing.
- The App's "connect USB auto-install" can re-run this route per boot; the
  permissive state is not persistent.

## Persistence / objective status

This route gives the stock UI/ANALOG row/input/overlay **per boot/session**,
but not true standalone boot persistence: permissive resets on power-cycle and
the inject loop needs ADB/root.  True "单独开机自动" still requires a boot-time
hook or an unlocked/flashable system — currently blocked by the bootloader/AVB.
The App can make the per-boot route one-click (USB-connected).

## Verification commands

```sh
tools/device/selinux_permissive.py --dry-run
tools/device/selinux_permissive.py
adb push tools/device/odji_inject.sh /data/local/tmp/odji_inject.sh
adb shell 'chmod 755 /data/local/tmp/odji_inject.sh'
adb shell 'setsid sh /data/local/tmp/odji_inject.sh </dev/null >/dev/null 2>&1 &'
adb shell 'tail -20 /data/local/tmp/odji/odji_inject.log'
adb shell 'getenforce'
# restore:
adb shell 'setprop dji.glasses_service 1'
tools/device/selinux_permissive.py --restore
```

## Live test (2026-12-08, device permissive)

- `selinux_permissive.py --dry-run` found exactly one candidate at
  `0x17b6648`; the 32-bit word was `0x01000000`, i.e. the device was already
  **permissive** (the user/previous run had switched it).  No `/dev/mem` write
  was needed.
- `odji_inject.sh` is running (`pid 2830`), and its manual
  `dji_glasses -g -f` child (`pid 2918`) has `display-hook.state pushes=7`.
  So the permissive manual stock UI **does initialise display/DSP** and pushes
  frames.
- `sendevent /dev/input/event0 1 158 1` + SYN + release triggered a new UI
  frame (`pushes` changed).  This is the correct control path for the stock
  EW UI: the app must send **Linux evdev key codes via `sendevent`**, not
  Android `input keyevent/tap` (which goes through the Android InputManager and
  does not reach `MxUserInput`).  `key.cmd` remains for the custom UI only.
- `getevent -pl` shows `event2` is the `ext_key` keyboard; `event0/1` are the
  goggles controls.  `sendevent` on `event0` requires root+permissive (both
  true here).  Map for the app buttons: BACK=158, ENTER=28, UP=103, DOWN=108,
  LEFT=105, RIGHT=106 (Linux codes; verify against event0/1).
- `capture-on` from `display-hook` only captured a **519 KB window** of the
  push buffer (plane 5) and the image is noise, not the visible frame.  The
  proper stock-UI capture stays the natartos `fb_shared`/display-engine path;
  physical eyes are the current verification.

## App integration update

- `RemoteInputModel` should emit `sendevent /dev/input/event0 ...` (Linux
  codes above) for stock-UI control; keep the `key.cmd` writer for the custom
  UI.  `tap` has no direct evdev equivalent on this UI; map click targets to
  5D/ENTER navigation or skip it.
- The App's "原厂 UI 注入" should: permissive check → `odji_inject.sh` →
  set flags (`analog-switch-on`, optional `analog-on`) → remote input via
  `sendevent`.  Restore: kill the inject loop, `setprop dji.glasses_service 1`,
  optionally `selinux_permissive.py --restore` / power-cycle.

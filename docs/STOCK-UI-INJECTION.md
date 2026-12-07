# Injecting ODJI mods into the init-launched stock UI (fw1600)

## Why this is the next step

`mod_display_hook` / `mod_sdr_view` / `mod_analog_switch` work when loaded by a
manually-launched `dji_glasses` (su domain), but that process often fails the
DSP/display init on fw1600 (`ss_dsp_framework_init` / `duss_event_create_client
failed`) and has no 1920×1080 display surface.  The **init-launched** stock UI
runs in `dji_services`, owns the display, and is the process whose
`Status → Switch → Select aircraft` list the user actually opens.

Goal: load the existing mods into that init-launched process with LD_PRELOAD,
without replacing the UI binary or losing the stock display/input.

## Constraints found on this device

- `su` cannot set `wrap.dji_glasses`, remount `/system`, or bind-mount; only
  `init`/the stock domains can.
- `/system` and `/vendor` are read-only/verity; adding the init rc/wrapper
  requires `adb disable-verity` + `adb remount` (userdebug), or a
  ptrace/frida runtime injection that avoids touching the system partition.
- The mods hardcode the runtime directory `/data/local/tmp/odji`
  (`shell_data_file`).  The `dji_services` domain may not be allowed to read or
  write `shell_data_file`; its own `/data/dji` (`dji_data_file`) is the safe
  runtime directory.
- A `.so` dlopen'ed by `dji_services` must be readable/executable for that
  domain.  `/data/local/tmp` is not a good location; put the loader/mods in
  `/system/lib64/odji` or `/vendor/lib64/odji` while the partition is remounted.

## Proposed layout

```
/system/bin/odji_ui                   # wrapper shell script (or setenv in the service block)
/system/lib64/odji/libodji_pathfix.so
/system/lib64/odji/libodji_loader.so
/system/lib64/odji/mods/*.so          # display-hook, sdr-view, analog-switch, analog-menu…
/data/dji/odji/                       # mod runtime data (dji_data_file; created by the wrapper)
    mods -> /system/lib64/odji/mods?  # or copy; loader ODJI_MODS_DIR points here
    analog.status, analog.cmd, *.log, flags…
```

`libodji_pathfix.so` (new, `ThirdParty/OpenDJI/mods/pathfix/pathfix.c`) is
preloaded **first** and rewrites `/data/local/tmp/odji` →
`/data/dji/odji` at the libc `open/fopen/stat/access/unlink/mkdir/opendir`
boundary.  The mods therefore need no source changes; only the loader's
`ODJI_MODS_DIR` must point at the executable mod directory.

Wrapper:

```sh
#!/system/bin/sh
mkdir -p /data/dji/odji
chmod 0777 /data/dji/odji
export ODJI_MODS_DIR=/system/lib64/odji/mods
export LD_PRELOAD="/system/lib64/odji/libodji_pathfix.so /system/lib64/odji/libodji_loader.so /system/lib64/odji/mods/mod_display_hook.so"
exec /system/bin/dji_glasses "$@"
```

Then change the `dji_glasses` service's `exec` path to `/system/bin/odji_ui`
(or add the equivalent `setenv LD_PRELOAD …` to the service block) in the
init rc that defines it.  Find it with:

```sh
adb shell grep -rn "service dji_glasses" /system/etc/init /vendor/etc/init
```

The definition was not in the files pulled so far (`recon/g3/` only has
`init.e3t.usb.rc`); pull it once ADB is back.

## Steps (destructive; back up first)

1. `adb root`; save copies of the init rc and the stock binary.
2. `adb disable-verity`; reboot; `adb root`; `adb remount` (system + vendor).
3. `mkdir -p /system/lib64/odji/mods`; push the loader, pathfix, and mods;
   push the wrapper to `/system/bin/odji_ui`; `chmod 755`.
4. Edit the `dji_glasses` service definition to run the wrapper (or add
   `setenv`).
5. Reboot; check `init.svc.dji_glasses=running`, the loader log under
   `/data/dji/odji/`, the display/input, and the stock
   `Status → Switch → Select aircraft` list for the **ANALOG** row.
6. Restore: revert the rc, uninstall the files, `adb enable-verity` / reflash
   if needed.  All runtime changes to the SDR/analog stack remain volatile.

## App integration (future)

The App can do steps 1–3 with a one-time "原厂 UI 注入" button (requires an
explicit risk confirmation for disable-verity), then step 4 needs the exact rc
path.  Until then the App's normal one-click installs into the su-domain UI
(valid for the SDR/scan; display may be limited on fw1600).

`libodji_pathfix.so` is prebuilt in `ThirdParty/OpenDJI/prebuilt/` and copied
into the App resources by `scripts/build-app.sh`; it is **not** added to the
custom-UI mods directory (it is not a mod).

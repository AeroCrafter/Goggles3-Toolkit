# Review: `tools/flash/install_plugin.sh` (before running disable-verity)

> **Applied**: the installer now writes `/system/odji/odji_ui.sh`, changes the
> service exec line to the wrapper, and keeps `mod_display_hook.so` out of the
> loader mods directory.  The S2 AP hook limitation remains.

Status: the installer has been fixed in this commit (wrapper + one-line service
patch + display-hook excluded from the loader mods).  It still requires the
user's explicit confirmation before `--disable-verity`.

## 1. `setenv` is not valid in an `on property:` action

`install_plugin.sh` appends:

```
on property:dji.glasses_service=1
    setenv ODJI_MODS_DIR /system/odji/mods
    setenv LD_PRELOAD /system/odji/libodji_loader.so /system/odji/mods/mod_display_hook.so
```

Android init's `setenv` is a **service option**, only valid inside a
`service` block.  In an `on` action it is parsed as an unknown command (the
action is dropped or init complains); the UI starts without LD_PRELOAD.
Also, `setenv` takes exactly two arguments, so the unquoted multi-file
`LD_PRELOAD` value is split and mangled.

Two correct options:

### A. Add the service options to the existing service block

```rc
service dji_glasses /system/bin/dji_glasses -g -f
    ...
    setenv ODJI_MODS_DIR /system/odji/mods
    setenv LD_PRELOAD "/system/odji/libodji_loader.so /system/odji/mods/mod_display_hook.so"
```

### B. Wrapper (safer, one-line rc change; recommended)

`/system/odji/odji_ui.sh`:

```sh
#!/system/bin/sh
export ODJI_MODS_DIR=/system/odji/mods
export LD_PRELOAD="/system/odji/libodji_loader.so /system/odji/mods/mod_display_hook.so"
exec /system/bin/dji_glasses "$@"
```

Then change only the service exec line:

```
service dji_glasses /system/odji/odji_ui.sh -g -f
```

The wrapper inherits the service's SELinux domain/user (the plan says the
init UI is `u:r:su:s0`, which can read `/data/local/tmp/odji`; if it is
actually `dji_services`, use `libodji_pathfix.so` + `/data/dji/odji`).

## 2. `mod_display_hook.so` is both preloaded and loaded by the loader

The script pushes **all** `mod_*.so` into `/system/odji/mods`, including
`mod_display_hook.so`, while also preloading it.  The loader will dlopen it as
a mod too, running its init/worker twice (duplicate interposition state).
Keep the display hook in `/system/odji/` only, or make the loader skip it.

## 3. The S2 analog payload is still volatile

The script copies `s2_ap_hook_g3.bin`, `s2_sdr_daemon`, `s2_usb3_ctl`,
`die_probe` into `/system/odji`, but nothing runs `s2_ap_bringup.py` at boot.
After a cold boot the Sparrow2 AP hook is gone, so `s2_sdr_daemon` alone
cannot receive analog video.  The "persistent plugin" as written persists the
**UI mods/stock ANALOG row**, not the S2 receiver.  For “眼镜单独开机也自动”
you still need either:

- a boot-time device-side bringup (S2 LK/UART is host-timed; hard from init),
  or
- flashing the S2 AP firmware / SWARM path, or
- accepting the current two-step: boot → App/ADB one-click bringup.

## 4. Minor checks

- Verify the rc path (`/system/etc/init/dji_glasses.rc`) and that
  `property:dji.glasses_service=1` is the trigger on this build.
- `mount -o rw,remount /system` from the su shell was denied on this device;
  `adb remount` after `disable-verity` is the path.  Don't rely on the
  fallback.
- Keep `cp -n $RC $RC.orig`; the uninstall is fine.
- Backups are claimed at `~/goggles-backup/`; verify their checksums before
  disabling verity.
- After flashing, the App's normal one-click/custom-UI path is redundant and
  can conflict; use the stock UI + the injected mods, and keep the SDR
  bringup separate.

## Suggested install flow after fixes

1. Back up/verify partitions.
2. `install_plugin.sh --disable-verity`; power-cycle; ADB back.
3. Push payload; write the **wrapper**; change the service exec line
   (backup `.orig`); keep display-hook out of `mods/`.
4. Power-cycle; verify `init.svc.dji_glasses`, the loader log, the stock
   ANALOG row, and that the display/input work.
5. The SDR bringup remains the separate volatile step until a boot path is
   designed.

## Pre-flash backup verification (2026-12-08)

`~/goggles-backup/manifest.json` contains 20 partitions.  We hashed every
`*.img` and compared size + sha256 against the manifest:

```
20/20 ok, bad=[], elapsed=0.8s
```

The `*_2` entries (`system_2`, `vendor_2`, `scp_2`, `tos_2`, `normal_2`,
`boot1`) are the **other A/B slot**, so they are expected to differ from the
primary slot; each still matches its own manifest hash.  Use
`tools/flash/verify_backup.sh` before disabling verity.

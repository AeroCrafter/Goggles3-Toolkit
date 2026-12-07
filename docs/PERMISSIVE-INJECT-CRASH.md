# Manual stock-UI crash analysis (odji_inject + permissive)

Tombstone `/data/tombstones/tombstone_01` (2026-12-07 23:40:35, manual UI pid 4871):

```
signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x9
Cause: null pointer dereference
Abort message: 'Can't get mb_channel, the rmlsync channel attr is not enabled'
backtrace:
  #00 libewrte_gfx_soft.11.00.so  EwReclaimMemory+224
  #01 libew_gls.so                ew_gui_thread+1808
  #02 libduml_osal.so
  #03 libc.so                     __pthread_start
memory near x8: /data/local/tmp/odji/mods/mod_analog_switch.so
```

Two independent problems are visible:

1. **rmlsync channel attr**: the manually launched `dji_glasses` (from the
   shell) does not have the init-service environment; `libew` aborts with
   `Can't get mb_channel, the rmlsync channel attr is not enabled`.  The
   natartos/shramko route must provide this (same attr/socket/init environment
   as the init-launched service).  This alone can kill the UI.
2. **analog-switch v0.5 in the crash path**: `x8` points into
   `mod_analog_switch.so`; the `EwReclaimMemory`/`ew_gui_thread` walks a pointer
   placed by the cloned item / `ItemProvider` vtable patches (Size/At), and
   hits null.  This is the user's v0.5 WIP; the `__vmt_DuStatusMenuUavSwitchItemProvider`
   (26/27) clone path is the prime suspect.

Also still true: `mod_display_hook.so` is **preloaded and present in `mods/`**,
so the loader loads it a second time.  Move it out of `mods/` (e.g. to
`/data/local/tmp/odji/mod_display_hook.so`) and preload only that path; keep
`ODJI_MODS_DIR` free of the display hook.  This removes one source of
double-init/crash noise before judging the v0.5 patch.

Control path (verified): `sendevent /dev/input/event0 1 158 1` + SYN + release
triggers UI frames; use Linux key codes (BACK=158 / ENTER=28 / UP=103 /
DOWN=108 / LEFT=105 / RIGHT=106), not Android `input keyevent`.

Restore: `kill` the inject loop, `setprop dji.glasses_service 1`,
`selinux_permissive.py --restore` (or power-cycle).

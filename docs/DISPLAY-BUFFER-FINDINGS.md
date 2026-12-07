# G3 fw1600 display buffer findings (2026-12-07)

Context: `mod_sdr_view` and `mod_reverse_view` need to blit a 640×360 ARGB canvas
into the Goggles UI's 1920×1080 frame.  Both discover candidate surfaces by
scanning `/proc/self/maps` for **rw** dmabuf/ion/gralloc mappings whose size is
exactly `1920*1080*4 = 8,294,400` bytes.  On the shipping fw1600 UI this
discovery returns **0 surfaces**, so neither the analog overlay nor the reverse
cast is drawn.

## Evidence

`/data/local/tmp/odji/sdr-view.log` (custom UI, 22:56):

```
find_surfaces #1: dmabuf_lines=145 parsed=145 parse_fail=0 max_size=40960 want=8294400
online: pid=7663 ppid=7602 tid=7706 surfaces=0 repush=0x722bad9244
debug_maps: lines=1208 dmabuf=0 sizes=0/0/0 frame_bytes=7e9000
```

`/data/local/tmp/odji/capture.meta` from the display-hook (same UI):

```
buf=0x7bdc7c52e8 plane=5 map=[7bdbc00000,7bdca00000) off=12341992 len=2338072
```

`capture.argb` is 2,338,072 bytes, i.e. the frame buffer's `/proc/self/maps`
mapping ends before a full 1920×1080 ARGB frame.  The mapping starts 12.3 MB
into a 32 MB region; the pushed pointer is near its end.

Conclusion: the UI's visible frame is **not** a single linear ARGB8888
8.29 MB mapping.  It is very likely a multi-plane / tiled (AFBC) or
stride-padded buffer, with the display engine's `display_handle` carrying the
geometry and format.  The overlay mods' 8.29 MB exact-size rule therefore
cannot match it.

## What would unblock it

1. Export the real geometry/format from `mod_display_hook`:
   `duss_hal_display_push_frame(handle, plane, buf)` only gives the pointer;
   the `handle` is the display engine context.  Dump the handle's first
   `0x100..0x400` bytes / known fields once (`display-args` flag), or call the
   display engine's getter for width/height/stride/format if exported.
2. If the buffer is AFBC/tiled, either:
   - write a matching-format blitter (AFBC encoder is non-trivial), or
   - request an ARGB overlay surface from the display engine instead of
     hijacking the pushed buffer, or
   - use the H.264 encoder / writeback path used by LiveView.
3. Until then, keep the analog overlay as the separate ODJI full-screen UI
   (`mod_analog_menu` / `sdr-view` canvas) which does not depend on the stock
   frame-buffer layout; the stock `ANALOG` row (`mod_analog_switch` v0.2) can
   still queue `source analog`, but the picture needs a display path.

The Mac-side G3 → Mac viewer is a separate, working path (RNDIS LiveView over
USB) and is not affected by this display-buffer issue.

## Verification commands

```sh
adb shell 'cat /data/local/tmp/odji/sdr-view.log | tail -5'
adb shell 'touch /data/local/tmp/odji/capture-on; sleep 2'
adb shell 'cat /data/local/tmp/odji/capture.meta'
adb shell 'cat /data/local/tmp/odji/display-hook.log | tail -20'
```

## Static follow-up (libduml_hal.so, 2026-12-07)

`duss_hal_display_push_frame` is exported by `/system/lib64/libduml_hal.so`
(not by `libpc_display`).  Disassembly of the 48-byte wrapper at `0x1fd3c`:

```
ldr x8, [x0, #0x10]   ; display object
ldr x9, [x8, #0x68]   ; ops vtable
ldr x3, [x9, #0xb8]   ; push_frame slot
br  x3                ; tail call with (handle, plane, frame_buf)
```

Related slots in the same ops vtable: acquire_plane `+0x98`, gfx_mapping_set
`+0x198`.  A display-hook experiment interposing the *exported*
`duss_hal_display_plane_gfx_mapping_set` / `duss_hal_display_aquire_plane`
wrappers did **not** log anything: the stock EW UI configures the plane
internally (inside libduml_hal), not through those exported wrappers.  The
handle/vtable is therefore the right place to inspect: on the first active
push, dump `handle`, `[handle+0x10]`, `[[handle+0x10]+0x68]` and the buffer,
then patch the acquire/gfx-mapping slots if needed.

The dump attempt could not run because `pushes=0` when the goggles display was
off; it will be repeated with the display awake (or by the stock UI path).

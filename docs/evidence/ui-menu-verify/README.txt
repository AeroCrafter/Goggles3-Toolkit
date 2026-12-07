UI / menu verification on G3 fw 01.00.1600 (no VTX required)

- ui-logs.txt: loader-side logs captured from /data/local/tmp/odji/
  * menu-inject.log shows the EW vtable patch being applied on fw 1600
    ("late vtable patch done") — the ODJI sidebar row path is active.
  * analog-menu.log shows the menu being opened by writing "analog" to
    /data/local/tmp/odji/menu.cmd ("on: theme=DJI Dark mode=0").
  * frames shows the display hook is pushing frames (health=1).
- on-glasses-canvas.png: the 640x360 ARGB canvas that the sdr-view mod
  blits full-screen on the goggles (captured from sdr-canvas.bin while the
  SDR was in ANALOG mode). This is exactly what the wearer sees when no VTX
  is locked: live RF spectrum + waterfall + FM discriminator + channel map.

VTX picture verification still needs a powered 5.8 GHz analog VTX; when it
appears, the daemon sets cvbs=1 and the canvas becomes the decoded video
frame (see tools/analog/watch_vtx.py).

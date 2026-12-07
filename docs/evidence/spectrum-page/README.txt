Stock-style analog spectrum page (daemon canvas, 640x360, blitted full-screen
by mod_sdr_view on the Goggles 3).

Captured 2026-12-07 from the live daemon with `spectrum on`:
  8 bands (A B E F R H L D) x 8 channels occupancy bars
  green = free (< -85 dBm), yellow = weak (-85..-70), red = busy (> -70)
  top-right band filter label, current tuned channel caret, footer legend

The image shown is exactly the canvas the UI mod blits on the goggles display.

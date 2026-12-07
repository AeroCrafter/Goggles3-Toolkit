Synthetic analog-video self test (no VTX required)

selftest_cvbs.c generates a standards-shaped NTSC composite waveform
(H-sync, broad V-sync pulses, blanking, 8-bar luma pattern + a moving marker),
FM-modulates it to 15.36 MSPS int16 I/Q and runs the *device* FM-CVBS
demodulator (ThirdParty/OpenDJI/sdr/fm_cvbs_demod.c).

- host-demod.png:      the same source demodulated on the Mac (host test build)
- on-device-canvas.png: the 640x360 ARGB canvas written by s2_cvbs_selftest on
                        the actual Goggles 3 (fw 1600) and blitted full-screen
                        by mod_sdr_view -> this is the picture the wearer sees.

Result: 8 grey bars + a white marker that moves, i.e. the "noise -> decoded
analog picture" video pipeline works end to end on the goggles, independent of
any VTX. A real VTX simply drives the same demodulator with camera video.

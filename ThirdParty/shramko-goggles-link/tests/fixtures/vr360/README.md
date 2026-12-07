Fixtures of tests/test_vr360_decode.py: text only, no video files in git.

`probe_*.txt` are synthetic stderr samples in the format of `ffmpeg -i <file>` (ffmpeg 7.1), written by hand
for the side-data parser (`spherical:` and `stereo3d:` lines). The test video clip is generated at test time by
`vr360/clipgen.py` into a temporary folder.

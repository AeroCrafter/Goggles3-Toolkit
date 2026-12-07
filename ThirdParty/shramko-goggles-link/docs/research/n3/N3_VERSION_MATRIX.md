# DJI Goggles N3 (zv300): firmware version matrix

> **Community measurement.** The numbers below are the contributor's own
> measurements from the signed OTA modules. The maintainers have not
> reproduced them.

What changes between N3 system-firmware versions, taken from the signed OTA
modules themselves — no goggles and no flashing involved. This is the version
coverage around the open question in #7: which steps exist between an early
N3 build and the newest one, and where offline inspection stops working.

## System firmware

| Version | Files in `system.img` | ELF | `dji_sys` bytes | `dji_sys` SHA-256 (first 16) | `dji_upgrade` bytes | Payload |
|---|---|---|---|---|---|---|
| 01.00.0112 | 1261 | 600 | 1 728 824 | `c90d9576cbc8e641` | 28 600 | plain |
| 01.00.0200 | 1261 | 600 | 1 728 824 | `c90d9576cbc8e641` | 28 600 | plain |
| 01.00.0300 | 1262 | 600 | 1 728 848 | `5922fa6861f1b9f4` | 28 600 | plain |
| 01.00.0400 | 1262 | 600 | 1 728 848 | `eb5a05bc46cba81e` | 28 600 | plain |
| 01.00.0500 | 1262 | 600 | 1 729 752 | `88d83b0b08255699` | 28 960 | plain |
| 01.00.0600 | 1263 | 600 | 1 729 712 | `6549438ecfe825b2` | 28 960 | plain |
| 01.00.0900 | 1266 | 601 | 1 729 688 | `181f4d39946ba7ca` | 28 960 | plain |
| 01.00.1000 | 1266 | 601 | 1 729 688 | `a05466db84e1c5dc` | 28 960 | plain |
| 01.00.1100 | — | — | — | — | — | **`UFIE`** |
| 01.00.1300 | — | — | — | — | — | **`UFIE`** |

Readings:

- **0112 and 0200 are the same build** as far as these binaries go: identical
  `dji_sys` hash and identical file count. A behavioural difference between them,
  if any, is not in this binary.
- **0300 and 0400 keep the same `dji_sys` size** but differ in hash — a patch,
  not a feature — which is consistent with their release notes being
  compatibility work for new aircraft rather than goggle features.
- **0500 is the first visible functional step**: `dji_upgrade` grows by 360 bytes
  and `dji_sys` by 904, and this is the build the #7 scan (0x60–0x6F) was run on.
- **0900 and 1000** add one more ELF (601 total) and keep the same `dji_sys`
  size with different hashes, so both carry a patch to the same code path.
- **1100 and 1300 were not unpacked offline**: their payload starts with the
  `UFIE` header instead of a plain image, so the columns above are empty for
  them. Static analysis of the N3 in this folder stays on 01.00.1000 or older.

The file counts are the whole `system.img` tree, not just binaries; the ELF
column counts files with a valid ELF header. `dji_sys` is the process that owns
USB composition, ADB gating and upgrade handling, which is why it is tracked
per version here.

## Side module

`zv300_1403` (GFSK, `48.00.07.47`) is byte-identical in 1100 and 1300
(88 128 bytes, SHA-256 `81091ef1…4be0`), and unchanged from the 1000 package.
It is a separate module with its own upgrade command (`0x0e03`), so a change in
system firmware does not imply a change in radio firmware.

## How these numbers were produced

1. Unpack the `.sig` module with `dji_imah_fwsig.py` (dji-firmware-tools).
2. `sdat2img` on `system.new.dat`, mount read-only, hash every file.
3. Store path, size and SHA-256 per file, one database per version.

The author's per-build file tables (`path,size,sha256`, one CSV per build from
`n3-0112.csv` to `n3-1000.csv`) are published by LAP87 as a gist:
<https://gist.github.com/LAP87/6ecf885774d443a606fb3ea6c30c56f7>. This is his
source data; it is not stored in this repository and we have not verified it.

Only the size and hash of signed DJI modules are recorded; nothing was written
to any device.

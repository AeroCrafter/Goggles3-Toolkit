# FCC / CE region files on Goggles 3 fw1600 (2026-12-08)

## Two different SD-card files

| File (SD root) | Effect | Evidence |
|---|---|---|
| `ham_cfg_support` (0 bytes) | FCC/HAM **unlock flag**; community method. Effect on fw1600 is unverified and may be ignored by newer firmware. | community reports; not referenced by name in `dji_sys`/`dji_glasses`/`dji_sdrs_agent` strings (likely consumed by the S2/air-unit firmware or an encrypted module). |
| `crackconfig` | CE/EU **override**. The `dji_sys` parser matches the file against an EU country-code table and forces CE. **Do not create it if you want FCC.** | see below. |

## `crackconfig` reverse engineering

`dji_sys` strings:

```
/mnt/media_rw/sdcard0/crackconfig
update_country_code
crackconfig file is detected   (boot/service log)
```

String xrefs at `0xa3e90`, `0xa790c`, `0xacaec` (periodic country-code sync
handlers) call `access()` on the path and set a state byte; the parser at
`0xe5810` reads the file and loops a 26-entry table at `0x19e110`:

```
AT BE BG CY CZ DE DK EE ES FI FR GB GR HU IE IT LT LU LV MT NL PL PT RO SE SI
```

i.e. exactly the EU/EEA country codes. A file whose content matches one of
these codes is the CE path. This is the opposite of the FCC/HAM flag, so the
App provides a **“移除 CE 覆盖（crackconfig）”** action for the SD root (also
removes the macOS `._crackconfig` AppleDouble).

## SDR country code path (next research target)

`dji_sdrs_agent` contains a dedicated `sa_country_code` module
(`hardware/dji/service/sdrs_agent/src/sa_country_code.c`):

```
sa_event_set_wireless_country_code
country code file_path param error
country code dir create failed:%d
country code file open failed:%s
country code data write failed:%s
country code data save to %s
country code file path not exist, no need update
country read failed:%d then delete file
country crc verify failed:%d then delete file
country code set succeed
```

So the agent receives a country-code event, writes a **CRC-protected country
code file** for the SDR (`country code data save to %s`), and the SDR consumes
it. The final RF region therefore comes from this file/event, not only the
`ham_cfg_support` flag.  Next steps: find the `file_path` and CRC format at
runtime (logcat of the sdrs_agent) and check whether a US code can be injected
directly; the `dji_sys` handlers `ac103/ac202/ac203` are the sources that feed
`sa_event_set_wireless_country_code`.

Until that is validated, the App treats `ham_cfg_support` as “written, must be
verified on the goggles” rather than a guaranteed FCC switch.

## `IDS: sdr_country_code` — the value to watch

`dji_sys` logs the actual value it uses for the SDR region:

```
IDS: sdr_country_code = 0x%x
```

The `ac103/ac202/ac203/ac205` handlers read the country code from the
aircraft/RC/WMS, then this IDS value is what the SDR agent forwards to the
Sparrow2.  For FCC testing, the App now shows the last
`IDS: sdr_country_code` line in the FCC toolbox (needs ADB); compare it before
and after the `ham_cfg_support` / country changes.  If it stays at the CN/CE
value, the file is not reaching `dji_sys`, and the next lever is this IDS
value / the `dji_sdrs_agent` CRC file, not the SD flag.

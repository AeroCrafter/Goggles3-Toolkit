# FCC / GPS 验证清单（断电重启后执行）

前置：`ham_cfg_support` 已在外部 SD（`/mnt/media_rw/sdcard0/ham_cfg_support`，0 字节）。
断电重启后按顺序完成：

## 1. 文件与持久状态
```sh
adb shell 'ls -l /mnt/media_rw/sdcard0/ham_cfg_support; ls /mnt/media_rw/sdcard0/crackconfig 2>&1'
adb shell 'getprop ro.boottime.init'    # 确认是新的 boot
```
- `ham_cfg_support` 应仍在；`crackconfig` 不应存在（否则会被强制 CE）。

## 2. FCC 是否被固件接受
```sh
adb shell 'tail -c 600000 /blackbox/system/system.log | grep -aE "IDS: sdr_country_code|sdr_country|ham_cfg"'
adb shell 'getprop | grep -iE "country|fcc|ham"'
```
- 期望 `IDS: sdr_country_code` 出现 US/FCC 对应的值；若仍 `country code is invalid` 或 CE 表，说明 fw1600 忽略 SD 文件，只能走 `mod_force_fcc`（UI 侧补丁）路线。

## 3. mod_force_fcc（UI 注入路线）
```sh
# 先确保标记存在（App 一键会先设标记再注入）
adb shell 'ls -l /data/local/tmp/odji/force-fcc-on'
adb shell 'tail -20 /data/local/tmp/odji/force-fcc.log'
```
- 期望 `patch result n=4`（不是 `disabled (no force-fcc-on)`）。

## 4. 图传/频道实测（眼镜 UI）
- 图传 → Pilot → Channel Mode → Manual：应能看到超出 CE 的频道列表；
- 记录实际可选频段/频道范围，和 CE 对比。

## 5. GPS 状态
```sh
adb shell 'ps -A | grep -iE "gps|sdrs"; cat /data/local/tmp/odji/gps-*.log 2>/dev/null | tail'
```
- App 的「关 GPS」是 GNSS 电源门控 keeper；重启后一键流程会重新拉起。

## 6. 模拟载荷恢复
重启后 SDR/注入都复位：
1. 眼镜插 USB → App「一键：模拟接收 + FCC + 关 GPS」；
2. 或 `g3-analog --resources <...>/analog --fcc-gps-off` + `--install`。

## 结论记录
- FCC 生效方式（SD 文件 / mod 补丁 / 两者）；
- 实际频道范围；
- GPS 是否稳定关闭；
- 模拟载荷是否自动恢复。

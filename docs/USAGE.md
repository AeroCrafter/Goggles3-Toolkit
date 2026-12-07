# Goggles3 Toolkit 使用说明（当前集成状态）

## 1. 一键模拟接收（原厂 UI 内注入）
1. 眼镜插 USB，App 会自动通过 DUML 打开 ADB（一次性、可逆）。
2. 点「一键安装模拟接收」。流程：
   - 部署载荷/mod 到 `/data/local/tmp/odji`（display-hook 只在顶层 preload，避免双载）；
   - S2 Sparrow2 bringup（OMC 校验 → LK 刷 hook → AP 枚举 → sdrs_agent → PING）；
   - `selinux_permissive.py --dry-run` → 需要时临时 permissive（断电恢复）；
   - `odji_inject.sh`：停 init UI，用同一 `/system/bin/dji_glasses` + LD_PRELOAD 重启，
     mod 在正常初始化的原厂 UI 里运行。
3. 眼睛端：长按 BACK > 1.2s 打开 ODJI 菜单；原厂「状态 → 切换 → 选择机型」里可用
   ANALOG 行（`mod_analog_switch`）。
4. 「恢复原厂」：kill inject、`setprop dji.glasses_service 1`、`selinux --restore`，
   同时 `s2_usb3_ctl restore` 把 RF 还给原厂。断电重启也会恢复。

## 2. 一键 FCC + 关 GPS
- 「一键：模拟接收 + FCC + 关 GPS」顺序：
  1. 写 SD `ham_cfg_support`/清 `crackconfig`；
  2. **先**设 `fcc-on`/`force-fcc-on` + `gpsOff`（`mod_force_fcc` 在 UI 加载时读 flag）；
  3. 安装模拟接收（注入时 FCC mod 已启用）；
  4. `fccAndGPSOff` 兜底。
- FCC 的 SD 文件需**断电重启**才生效；`ham_cfg_support` 在外部 SD
  （`/mnt/media_rw/sdcard0`）。
- `mod_force_fcc` 生效时 `force-fcc.log` 显示补丁结果（`patch result n=4`）。
- GPS 关闭走 GNSS 电源门控（`dji_sdrs_agent` 的 keeper）。

## 3. 反向投屏（Mac → G3）
- 已集成 [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)
  （AGPL-3.0，`ThirdParty/shramko-goggles-link`，打包进 `Resources/shramko`）。
- App「反向投屏」按钮 = `mac/goggles_link_mac.py`：Mac 屏幕 → VideoToolbox H.264 →
  USB → 眼镜 `eyepiece_bridge`（VC8000D 硬解）→ 显示，~100 fps/1080p。
- 停止会 `--stop-receiver` 恢复原厂 UI / SELinux。
- CLI 调试：`g3-analog --resources <...>/analog --reverse-shramko --source test --seconds 10`
  / `--reverse-stop`。
- 风险：临时 ADB root/permissive；断电完全恢复；可能影响 DJI 保修/账号（自行评估）。

## 4. 投屏（G3 → Mac）
- App 的 LiveView（`g3-usb-receiver` + `g3-video-decoder`）已实测 1920×1080。
- 需要眼镜 OTG/RNDIS 模式；ADB 模式与 LiveView 互斥。

## 5. 固件覆盖
- G3 fw 01.00.1400/1600（e3t_zv902）、N3 01.00.0900（e3t_zv300）；
- 未知 AP 布局会先校验并中止；`selinux_permissive.py` 按 `selinux_state` 结构匹配，
  不硬编码固件地址；S2 侧靠 OMC（0x894）校验。

## 6. 已知限制
- 模拟 SDR/注入都是**易失**的，断电重启后需重新「一键安装」（App 可自动安装）。
- `/system` rc 永久刷入被 bootloader/AVB 挡住（`adb disable-verity` 无效）。
- 反向投屏与模拟接收共用原厂 UI/ADB，二者不能同时注入；FCC 文件是持久的（SD）。

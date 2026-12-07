# 早上从这里开始：把模拟图传显示到 G3

> 2026-12-08 深夜收尾。设备当时被实验弄到 `adb offline`（需要断电重启一次）。
> 下面命令在 Mac 上运行，仓库目录：`/Users/derek/AI-Agent-Workspace/Goggles3-Toolkit`

## 0. 准备

1. 眼镜**关机再开机**（断电重启，恢复 USB）。
2. 用 USB 线接电脑，**关掉 DJI Assistant 2**（否则占用厂商接口，ADB 打不开）。
3. 等 20 秒，确认 `adb devices` 能看到设备；看不到就跑：
   ```bash
   recon/venv/bin/python tools/analog/g3_analog_flash.py --duml-only
   ```

## 1. 先验证"显示通路"（不需要 VTX，约 2 分钟）

```bash
python3 tools/analog/install_analog_display.py --no-bringup
python3 tools/device/verify_analog_display.py --png /tmp/g3_analog_verify.png
```
- 脚本会：permissive（临时）→ 部署 payload → 把 mod 注入正在运行的原厂 UI；
- verify 会往眼镜画一段**彩色竖条**并自动抓屏判定 PASS/FAIL；
- 此时眼镜屏幕上应该出现彩色条（或动画占位画面），说明"模拟画面 → 眼镜屏幕"这条路通了。

## 2. 打开真实模拟图传（Sparrow2 射频）

```bash
python3 tools/analog/install_analog_display.py            # 含 Sparrow2 bringup + daemon
# 或者一条命令跑完安装+验证+证据收集：
python3 tools/analog/run_analog_e2e.py
```
- bringup 是易失的（断电恢复原状），失败会打印原因；
- daemon 起来后会自动 `source analog` + `scan`（一键扫频）并锁定最强信道；
- 打开你的模拟 VTX（5.8G），眼镜上应该出现实时画面。

## 3. 用原厂界面切换

- 眼镜实体键：**状态 → 切换 → 选择机型 → ANALOG**（列表最后一行）→ 进入模拟画面；
- 或者任意界面**长按 BACK 1.2 秒**：模拟画面 ↔ 原厂界面 双向切换；
- 退出后原厂 UI 自动重绘覆盖。

## 4. 如果没画面

| 现象 | 处理 |
|---|---|
| 彩色条测试 FAIL | `adb shell tail -50 /data/local/tmp/odji/analog-overlay.log`；确认 `screencap`/`analog-overlay` 两个 mod 已加载 |
| 注入失败 | 先 `python3 tools/device/selinux_permissive.py` 再重跑安装；或看 `odji_inject.log` |
| bringup 失败 | 看 `.build/analog-bringup.log`；断电重启眼镜后重跑；确认没有别的程序占用 USB |
| VTX 有信号没锁定 | `adb shell 'printf "rescan\n" >> /data/local/tmp/odji/analog.cmd'`；或看 `analog.status` 里的 hsync/lock |
| 想恢复原厂 | `adb shell 'rm -f /data/local/tmp/odji/analog-on'`，重启眼镜即彻底恢复（不写任何分区） |

## 5. 回滚/安全

- permissive 只写内核 selinux_state，**断电即恢复 enforcing**；
- 不写 `/system`、`/vendor`、boot，不改分区；
- `tools/device/odji_restore.sh` 恢复原厂 UI；`tools/analog/g3_analog_flash.py --restore` 停 daemon。

## 相关文档

- `docs/ANALOG-DISPLAY-PATH.md`：显示通路架构/已验证项/原理；
- `docs/ANALOG-FLASH.md`：SDR 射频/扫描/锁定/去噪细节；
- `docs/FLASH-PLUGIN-PLAN.md`：注入方案与踩坑记录。

## 追加：自动模式已武装（2026-12-08 00:55）

当前眼镜已经处于"待机自动模式"（不需要你操作）：
- Sparrow2 AP hook 在线，`s2_sdr_daemon` 运行中（analog 源，锁在扫描最强信道，`frames` 持续增长）；
- `analog_autoshow.sh` 看门狗在跑：
  - 没有 CVBS 锁定时每 60 秒自动重新扫频（47 信道）；
  - 一旦扫到 **CVBS 锁定（真实模拟 VTX）**，自动打开 `analog-on` → `mod_analog_overlay`
    立刻把解调画面全屏画到眼镜面板；
- 你要做的只有：**给模拟 VTX 通电**（和眼镜在同一 5.8G 频道范围内即可），眼镜会自动搜索、锁定、
  显示实时画面（戴上看即可）。

注意：眼镜若断电，Sparrow2 hook 会恢复原厂（易失），需要重新跑
`python3 tools/analog/install_analog_display.py` 恢复自动模式。

## 重要：不要用 kill -9 直接停 daemon

`kill -9 s2_sdr_daemon` 会让 Sparrow2 的 `usb0bulk10` 留在 EPROTO，之后 daemon 启动会
报 `ERROR: Sparrow2 AP hook ping failed`，必须重新跑 `s2_ap_bringup.py`。
优雅停止用：

```bash
adb push tools/device/odji_rf_stop.sh /data/local/tmp/ && \
adb shell 'chmod 755 /data/local/tmp/odji_rf_stop.sh; sh /data/local/tmp/odji_rf_stop.sh'
```

## 支持/不支持的模拟频道

- 支持（硬件 Band 4 扩展 5470.5–5969.5 MHz）：Raceband R1–R8、Boscam A/B/E、
  Fatshark F、H、O 等，共 47 个常用频道自动扫描；
- 不支持：5.6G 低频段中 < 5470 MHz 的部分（如 L 频段 5333–5453、U 频段 5325–5463），
  硬件可调范围外，无法锁定。

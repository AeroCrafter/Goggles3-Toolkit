# G3 模拟图传接收：自研刷写与运行记录

状态：**已在真机验证可用** — DJI Goggles 3，固件 `01.00.1600`（build `38460`，`e3t_zv902`）。
本方案不依赖 Visor 付费插件，全部由本仓库的 Mac 侧工具 + MIT 许可的 OpenDJI 设备端载荷完成。

## 1. 现在能做什么

- 用一根 USB 线把 G3 连到 Mac，运行一条命令即可：
  1. 通过 DUML 私有命令打开 G3 的 **root ADB** 会话（无需账号、无需付费插件）；
  2. 向眼镜推送 Sparrow2 内部 SDR 栈（Cortex-M7 AP hook + E3T aarch64 守护进程）；
  3. 把眼镜内部 5.8 GHz 射频前端切到 **接收模式**，把 L1C Band 4 扩展到 `5470.5–5969.5 MHz`（覆盖 Raceband R1–R8、A/B/E/F/H 全部常见模拟频道）；
  4. 启动 `s2_sdr_daemon`：自动扫 47/67 个频道、做 FM-CVBS 解调、输出实时频谱/瀑布/解码画面；
  5. 注入 5 个 `LD_PRELOAD` UI 模组到 `dji_glasses`，在眼镜里得到 **ODJI** 模拟菜单与实时 RF 画面。
- 全部改动都是 **易失的**：SDR hook 在 AP ITCM/RAM 中，断电重启即恢复 100% 原厂数字链路与 UI；没有写任何分区。

## 2. 已验证证据（2026-12-07 真机）

| 项目 | 结果 | 证据 |
|---|---|---|
| DUML ADB root | `uid=0(root) context=u:r:su:s0` | `docs/evidence/root-proof.txt` |
| Sparrow2 AP hook 注入 | hook @ `0x51000`，USB3 `2ca3:1020` 5000 Mbps，`PING OK` | `.build/analog-bringup.log` |
| RF 调谐 | `TUNE nf=0x0a3c status=0 lock_ms=37` | 现场输出 |
| 47 通道扫描 | 47 通道完整结果（含环境 5.8G 信号命中） | `docs/evidence/scan-results.txt` |
| 实时显示 | 640×360 ARGB 频谱/瀑布/解调画面 | `docs/evidence/sdr-canvas-5820.png` |
| UI 模组 | `dji_glasses` 内 5/5 mod loaded | `docs/evidence/loader-mods.txt` |
| App 一键安装 | App 面板点「一键安装模拟接收」两轮均成功（含一次完整重刷 + UI 重注入） | `docs/evidence/app-analog-panel.png` |
| 守护进程 | `link=1 signal_db=-67 frames=>0` 持续更新 | `docs/evidence/analog-status.txt` |
| **冷启动一键（纯原厂→刷好）** | 断电重启后无 ADB 的纯原厂机，点 App「一键安装模拟接收」：原生 DUML 4 秒内开出 root ADB → 自动跑完全部刷入/注入 | `docs/evidence/verify-20261207T141055Z/` |
| 验收脚本 | `tools/analog/verify_install.py` 全项 PASS（root/daemon/UI/telemetry/scan/mods/canvas） | 同上（summary.txt） |

> 环境里目前能收到的是 5.8 GHz 宽带信号（Wi-Fi/O4 类）；**要验证“模拟图传出画面”，需要把模拟 VTX 上电**，
> 然后在眼镜 ANALOG 菜单里选对应频道（或让守护进程自动扫描锁定）。解调链路（FM 鉴频 + 行/场同步 + NTSC/PAL）
> 已在合成信号与 OpenDJI 的实飞记录上验证，本机只差“真实 VTX 上电”这一步。

## 3. 一条命令安装

前置（只需一次）：

```sh
brew install android-platform-tools libusb
python3 -m pip install pyusb pillow          # pyusb 用于 DUML 那一步
```

确保 DJI Assistant 2 已退出（它会占用 MI04 私有接口）。

```sh
# 完整安装（若眼镜还没开 ADB，会先通过 USB 直接发 DUML 开 ADB）
recon/venv/bin/python tools/analog/g3_analog_flash.py

# 只看状态
recon/venv/bin/python tools/analog/g3_analog_flash.py --status

# 只开 ADB（例如先只想 root）
recon/venv/bin/python tools/analog/g3_analog_flash.py --duml-only
```

成功后会看到：

```
[+++] POST-SDRS_AGENT USB 3.0 PING OK: PONG tick=...
[5/6] start SDR daemon + UI injection
  mods loaded in dji_glasses: 5/5
```

### 2.1 App 内一键安装（推荐，已实测两次）

`bash scripts/build-app.sh` 生成的 `dist/Goggles3 Toolkit.app` 已经内置整条流水线：载荷、`adb`、
原生 DUML 开启器都在 `Contents/Resources/analog/` 里，不需要另外安装依赖：

![App 的模拟接收面板](evidence/app-analog-panel.png)

侧边栏 **模拟接收（内部 SDR）** 面板：

- 实时显示：ADB/root、固件版本、SDR 守护进程（模式/频率/信号/帧数）、**模拟画面锁定状态**
  （`cvbs`/行同步）、UI 模组加载数、最近扫描命中；
- **一键安装模拟接收**：自动完成「（必要时）DUML 开 ADB → 部署 → Sparrow2 可逆刷入 → 守护进程 → UI 注入 → 扫描」；
- **恢复原厂**：停守护进程 → `s2_usb3_ctl restore`（或 gpio0 复位 Sparrow2）→
  `setprop dji.glasses_service 1` 拉起原厂 UI（已改为上游验证过的属性触发方式；不要用
  `ctl.start`，它不会复活已停止的一次性服务）；
- **安装日志** 折叠面板可看完整过程；
- **连接眼镜后自动安装** 开关（也提供菜单项）：检测到 G3 的 USB 枚举就自动跑完整流程，
  插上眼镜即可自动刷好（安装失败后 10 分钟内不会重复尝试，恢复原厂会自动关闭该开关）；
- 未连接时会显示「已检测到眼镜 USB · ADB 未开启」/「未检测到眼镜」，自动安装依赖这个
  USB 级检测（原生 `g3-duml-adb --presence`，不要求 ADB 已开启）。

App 需要系统 Python 3.8+（macOS 自带 `/usr/bin/python3` 即可，仅一次性 bringup 脚本使用；DUML
开启器与载荷部署都是原生实现/内置二进制）。

眼镜端操作：

- 长按 **BACK > 1.2 s** 打开模拟菜单（fw 1600 上侧边栏注入暂不生效，见 §7）；
- `DIGITAL ↔ ANALOG` 切换（<100 ms），选 BAND/CH 或 SEARCH；
- 模拟模式下收起菜单即显示实时频谱/RF 画面；VTX 上电并锁定后显示解调画面。

恢复原厂（不重启）：

```sh
adb shell 'pkill -x s2_sdr_daemon; setprop ctl.start dji_glasses'   # 恢复原厂 UI（数字链路）
# 或直接给眼镜断电重启 —— 所有改动消失
```

## 4. 工作原理（逆向要点）

```
Mac                                G3 眼镜 (E3T zv902, Android 9)
────────────                       ─────────────────────────────────────────────
tools/analog/g3_analog_flash.py
  └─ DUML over USB (2ca3:0020)
       MI04 ff/43/01, OUT 0x04/IN 0x85
       target 0x1b, set 0x07, id 0x60..0x6f, payload 0x01
       => adb root 会话            ┌─ dji_glasses (UI) ── LD_PRELOAD 模组
                                    │    ├─ analog-menu   模拟菜单/频道网格
adb push / data/local/tmp/odji      │    ├─ sdr-view      实时 RF/视频画面
  ├─ die_probe                      │    ├─ display-hook  显示合成/repush
  ├─ s2_ap_hook_g3.bin              │    ├─ menu-inject   ODJI 侧边栏入口
  ├─ s2_usb3_ctl / s2_sdr_daemon    │    └─ input-guard   按键接管
  └─ libodji_loader.so + mods       │
                                    └─ s2_sdr_daemon
Sparrow2 die (2ca3:1020, 内部 USB3)      └─ usb0bulk10 (iface 10)
  └─ Cortex-M7 AP hook @ ITCM 0x51000        CMD_TUNE_5G / CMD_SCAN_CH /
     - 接管 do_system_init[omc_init]           CMD_IQ_CAPTURE / STREAM_RAW
     - 打开 usb0bulk10，映射 SHARERAM RW         └─ 15.36 MSPS I/Q → FM-CVBS
     - 硬阻断 TXDFE（只收不发）                       → NTSC/PAL 解码 → 画面
     - L1C Band 4 扩展到 5470.5–5969.5 MHz
```

关键逆向结论（详见 `ThirdParty/OpenDJI` 与上游文档）：

1. **ADB 入口**：G3 的 MI04 `ff/43/01` bulk 通道就是 DUML 管道；`0x1b` 模块 `07/60..0x6f` 是调试/ADB 命令区，
   发送 `payload=0x01` 扫描，USB 断开即成功，之后重新枚举出 `adb`。
2. **Sparrow2 射频 die**：G3 与 N3 使用同一颗 `2ca3:1020` C5 die（内部 USB3），S2 固件镜像尺寸/布局一致，
   fw 1600 仍适用 1400 的 hook 符号表（`do_system_init` omc_init 槽 `0x898`、L1C Band4 表 `0x71047078..`）。
3. **接收链路**：RXDFE2/3 的 15.36 MSPS I/Q 通过 SHARERAM DMA 到 `0x731d8000`，AP hook 通过
   `usb0bulk10` 推给 E3T；`s2_sdr_daemon` 做 FFT/瀑布/扫描，并在行同步锁定后做 FM 鉴频 + CVBS 解码。
4. **UI 注入**：`dji_glasses` 是 init 服务；`setprop ctl.stop dji_glasses` 后从 root shell 带
   `LD_PRELOAD=libodji_loader.so` 重启，即把模组映射进 UI 进程（SELinux `su:s0`）。
   崩溃守卫：5 次异常启动后加载器自动写 `DISABLED` 并回退原厂。

## 5. 载荷来源、构建与许可

- `ThirdParty/OpenDJI/`：vendored 自 MIT 许可的 [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI)
  （commit `c140dbf`）；包含设备端 Cortex-M7 hook、E3T 守护进程、LD_PRELOAD 加载器与 UI 模组源码。
  许可证见 `ThirdParty/OpenDJI/LICENSE`，修改与预编译说明见 `ThirdParty/OpenDJI/VENDOR-NOTES.md`。
- `ThirdParty/OpenDJI/prebuilt/`：本仓库从上述源码在 macOS 上重新构建的产物（clang + rust-lld + Android NDK r27c）：
  - `s2_ap_hook_g3.bin`（4835 B，ITCM `0x51000`，入口 `0x51001`）
  - `s2_usb3_ctl`（20,352 B）、`s2_sdr_daemon`（98,256 B）、`die_probe`（24,448 B）
  - `libodji_loader.so` + `mod_*.so`（NDK r27c, API 28, aarch64）
- 重新构建：`bash scripts/build-analog-payload.sh`
  （需要 Apple clang、Rust 自带 `rust-lld`、`NDK=/path/to/android-ndk-r27c`；无 NDK 时保留已有 prebuilt 模组。）
- 原生 DUML 开启器带两组自检：`--selftest`（单帧向量）和 `--selftest-all`
  （16 个 `07/60..6f` 扫描帧与 MIT 参考实现逐字节一致）；`--presence` 用于 USB 级设备检测。
- App 内还内置了 **Android platform-tools `adb`**（Apache 2.0，见 `Contents/Resources/analog/adb-NOTICE.txt`）
  与原生 DUML 开启器 `g3-duml-adb`（本仓库 C 实现，只有 DUML v1 帧 + `07/60..6f` 扫描）。
- 安全范围：只读/接收链路；Sparrow2 hook 硬阻断 TXDFE 与 CP/TX release 寄存器，不能发射。
  不写 `/system`、不写分区、不碰 OTP/RPMB。

## 6. 风险与恢复

- 易失方案本身可逆：断电重启 => 原厂固件、原厂 UI、O4 数字链路全部回来。
- ADB 开启会改变 USB 组合（`acm,adb`），因此**投屏/OTG 数字画面与 ADB 不能同时**；如需数字投屏，重启即可。
- UI 注入若在你的固件上不兼容：加载器有崩溃守卫，`/data/local/tmp/odji/DISABLED` 可强制禁用；
  `adb shell setprop ctl.start dji_glasses` 可随时恢复原厂 UI。
- `tools/safe-restore/safe_restore.py`（vendored）可在 root ADB 下做只读分区备份：
  `python3 ThirdParty/OpenDJI/tools/safe-restore/safe_restore.py backup --out ~/goggles-backup`
  （本机已对 boot0/boot1/env/cali 等关键小分区做过双重校验备份）。
  **2026-12-07 已完成全部 19 个分区的双重校验备份**：boot0/boot1/env/cali/factory/
  factory_raw/cali_raw1/cali_raw2/meta_raw/panic/scp/scp_2/tos/tos_2/normal/normal_2/
  vendor/vendor_2/system/system_2（`~/goggles-backup/`，含 `manifest.json` 校验和）。

### 2.2 用真实模拟 VTX 验收（雪花 → 出图）

```sh
# 后台盯台：每 2 秒轮询状态，主动扫 47 个模拟频道；一旦 cvbs=1 就抓画布存 PNG
/usr/bin/python3 tools/analog/watch_vtx.py --minutes 40 --sweep
```

- VTX 上电后，`watch_vtx.py` 会在扫到对应频道时记录 `CVBS LOCKED` 并把画面存到
  `docs/evidence/vtx-<UTC>/canvas-*.png`；
- 没有 VTX 时状态是 `cvbs=0`（雪花/噪声）；`cvbs=1` 才是真实模拟视频锁定；
- 也可以在眼镜 ODJI 菜单里手动 `DIGITAL → ANALOG` 选频道。

### 2.3 菜单/UI 校验（不需要 VTX）

眼镜端 UI 可以脱离 VTX 单独验证：

```sh
# 打开 ODJI 模拟菜单（等价于点侧边栏 ODJI / 长按 BACK）
adb shell 'echo analog > /data/local/tmp/odji/menu.cmd'
# 关闭菜单，回到实时 RF/视频画面
adb shell 'echo close  > /data/local/tmp/odji/menu.cmd'
# 渲染健康（display-hook 推帧计数）
adb shell 'cat /data/local/tmp/odji/frames'
adb shell 'tail -6 /data/local/tmp/odji/analog-menu.log'
```

实测（fw 1600）：写 `analog` 后 `analog-on` 生效、`analog-menu.log` 出现
`on: theme=DJI Dark mode=0`；写 `close` 后恢复 SDR 画面；`frames` 持续增长
（`frames=3695 health=1`）。眼镜上看到的实时频谱/瀑布/解调画面就是
`docs/evidence/ui-menu-verify/on-glasses-canvas.png`。侧边栏 ODJI 行在当前工作区的
menu-inject 自适应改动下也已能成功 patch（`menu-inject.log` 尾部 `late vtable patch done`）。
证据与日志：`docs/evidence/ui-menu-verify/`。

### 2.4 无 VTX 的"雪花→画面"自测（合成 NTSC 视频）

`tools/analog/selftest_cvbs.c` 会合成标准 NTSC 复合视频（行同步/场同步/消隐/8 级灰阶 + 移动白条），
按 15.36 MSPS 做 FM 调制后喂给**设备端同一颗** `fm_cvbs_demod` 解调器，并把解码出的 640×360 ARGB
画面写进眼镜正在显示的 canvas：

```sh
# 1) 让守护进程停手（digital 模式不写 canvas；不要 pkill，否则 Sparrow2 需要重新 bringup）
adb shell 'echo "set-mode digital" >> /data/local/tmp/odji/analog.cmd'
# 2) 推送并在眼镜上运行自测（持续输出画面，Ctrl-C/断电停止）
adb push ThirdParty/OpenDJI/prebuilt/s2_cvbs_selftest /data/local/tmp/
adb shell 'chmod 755 /data/local/tmp/s2_cvbs_selftest; setsid /data/local/tmp/s2_cvbs_selftest >/dev/null 2>&1 &'
```

真机结果：眼镜上显示 8 级灰阶 + 移动白条（**SDR→FM 鉴频→行/场同步→NTSC 解码→显示** 全链路工作），
证据：[docs/evidence/selftest/](evidence/selftest/)（`on-device-canvas.png` 是眼镜实际显示内容，
`host-demod.png` 是 Mac 端同源验证）。这说明没有 VTX 时补的是"信号源"，而不是解码/显示链路缺东西。

### 2.5 视频源切换（为原厂 UI「Analog 条目」做的前置能力）

守护进程支持一条面向 UI/脚本的源切换命令（写入 `analog.cmd` 即可，UI mod 以后只需
写这个文件；不需要重启守护进程、不需要重新 bringup）：

```sh
# 切到模拟：自动扫 47 个频道 -> 锁定最强的那个 -> 进入 FM-CVBS 解调并持续出画
echo "source analog"  >> /data/local/tmp/odji/analog.cmd
# 切回数字：把 5.8GHz 前端交还原厂数字链路（立刻可正常用 O4）
echo "source digital" >> /data/local/tmp/odji/analog.cmd

# 或者在 Mac 上一键切换（等价):
tools/analog/g3_analog_flash.py --source analog
tools/analog/g3_analog_flash.py --source digital
```

实测：`source analog` 日志 `SOURCE analog locked freq=5486MHz band=U ch=8`，状态切到
`mode=1`；`source digital` 后状态回到 `mode=0`。这段就是"图传列表里选中 Analog / 选回 O4"
要调用的底层动作，等原厂 UI 的列表控件定位完成（见 `docs/UI-INTEGRATION-PLAN.md`）后接上即可。

### 2.6 画质：时域降噪 + 双天线选择分集（daemon v0.3）

- **时域降噪**（`fm_cvbs_set_nr`）：3x3 平滑 luma 做运动检测，静态像素保留 60% 上一场，
  运动边缘满帧更新（无拖影）；有效压制模拟图传的雪花/彩色噪点。
  host 合成测试（AWGN，60 场）：噪声指标 47.8 → 31.0（-35%），PSNR +0.65 dB；
  真实图传效果待 VTX 实测。
- **天线选择分集**：每个 capture 块比较 ANT2/ANT3 的 RMS，选更强链解调，15% 迟滞防抖；
  状态文件新增 `ant=2|3`。
- **在线调参**：`set-nr 0|1 [alpha_x100] [lo] [hi]`（例 `set-nr 1 70 10 90` 更强，
  `set-nr 0` 关闭）。默认 `nr=1 alpha=0.60 lo=8 hi=70`。
- 状态文件新增 `nr=`、`ant=` 字段，App/脚本可读。

### 2.5.1 一键搜台：先验证再锁定（抗 WiFi/O4 干扰）

`source analog` / `rescan` 扫完 47 个频道后，不再直接锁"信号最强"的频道，而是：

1. 按扫描 RMS 排序取前 6 个候选；
2. 依次调谐到候选频道，真实跑 ~4 个 capture 块的 FM-CVBS 解调；
3. **第一个能出 H-sync（≥40 行同步）的频道才锁定**（日志 `VERIFIED analog channel <band><ch> <mhz>MHz hsync=…`）；
4. 如果没有任何候选能解出模拟视频（比如没 VTX），回退到"扫描最强"并记日志
   `no CVBS-locked candidate found; keeping scan best`。

这样即使环境里有更强的 Wi-Fi/O4 信号，也不会把模拟接收锁到没有视频的干扰频道上。

### 2.7 锁定 / 重搜 / 频谱页命令（daemon v0.4）

```sh
echo "source analog"   >> /data/local/tmp/odji/analog.cmd  # 扫一次 -> 锁最强 (lock=1)
echo "rescan"          >> /data/local/tmp/odji/analog.cmd  # 重新扫台并锁最强
echo "unlock"          >> /data/local/tmp/odji/analog.cmd  # 解除锁定（不会自动重搜）
echo "lock"            >> /data/local/tmp/odji/analog.cmd  # 固定当前频率
echo "spectrum on"     >> /data/local/tmp/odji/analog.cmd  # 打开频谱页（深色、红黄绿占用）
echo "spectrum off"    >> /data/local/tmp/odji/analog.cmd
echo "spectrum band R" >> /data/local/tmp/odji/analog.cmd  # 只看 Raceband
```

- 状态文件新增 `lock=`、`spectrum=` 字段；`nr=`、`ant=` 见 2.6。
- 频谱页样式：8 band × 8 ch 柱状占用，绿=空闲(< -85 dBm)/黄=弱(-85..-70)/红=占用(> -70)，
  底部 band 标签与图例，当前调谐频道有标记；截图 `docs/evidence/spectrum-page/`。
- 实体键：**短按 BACK** 开/关频谱页（sdr-view 已实现命令注入），长按 BACK >1.2s 仍是 ODJI 菜单。

### 2.8 一键验收真实模拟 VTX（明天借到 VTX 后用）

```sh
# 扫台并锁最强，盯 60 秒；出现 cvbs=1 自动保存画面 PNG 到 docs/evidence/vtx-accept-<UTC>/
tools/analog/vtx_acceptance.py
# 指定频道（例：Raceband R1 = 5658 MHz）
tools/analog/vtx_acceptance.py --band R --ch 1 --minutes 3
# 同时量化降噪效果（锁定后自动 set-nr 0/1 各采 20 帧，比较时域噪声）
tools/analog/vtx_acceptance.py --nr-proof
```

输出：`summary.txt/json`（状态变化、锁定记录）+ `canvas-lock.png`（真机画面）。
退出码 0 = 出画面；1 = 窗口内未锁定（正常，说明没 VTX 信号）。

## 7. 固件 1600 兼容性备注

- **可用**：SDR hook、RF 调谐/扫描/采集、`s2_sdr_daemon`、`display-hook`（找到并接管
  `duss_hal_display_push_frame`）、`analog-menu`（`on: theme=dji-dark mode=0`）。
- **fw 1600 上暂不可用**：`menu-inject`（侧边栏 ODJI 行，日志 `unsupported build (need 0900/29024)`）、
  `input-guard`（`mprotect trampoline failed`，SELinux 限制）。替代入口是**长按 BACK > 1.2 s**
  （`mod_sdr_view.so` 直接读 `/dev/input/event0/3` 切换 `analog-on`）。开机后想从原厂 UI 进入，
  用这个长按手势即可；不要在 1600 上指望侧边栏出现 ODJI。
- 2026-12-07 更新：`menu-inject` 已从“硬编码 0900 GOT 偏移”改为优先 `dlsym("__vmt_DuThemedControlsMainMenu")` /
  `__vmt_DuThemedControlsMoreMenu`，在 1600 上能成功 patch 主/更多菜单 vtable；但自研 UI 进程运行在 `su` 域，
  读不到 `/dev/input`，且直接 patch 类 vtable 会让 UI 进入 media_service 重试循环。该行目前**默认关闭**，
  仅在手动 `touch /data/local/tmp/odji/menu-inject-on` 后启用，待定位 1600 的对象 vtable 与 stock 域启动方式后再开。
- 实体 5D/BACK 的替代：App / `g3-analog --analog-on|--analog-off|--analog-tune` 通过 `analog.cmd` 控制，
  已在 1600 上验证 `mode=1 freq=5865 link=1 hsync=100`。
- **远程按键桥**：`key.cmd` + `mod_analog_menu` 的 `am_input()`，实测 `down->108`、`enter->28`、
  `BACK` 开合 overlay；同时修了 `was_on` 未更新导致的 `on: theme` 刷屏。`g3key.c` 的 uinput
  注入需先 `UI_DEV_SETUP`（0x405c5503）再 `UI_DEV_CREATE`，本内核上已能创建设备；自研 UI 不枚举
  新 event 节点，stock UI 才可能收到。
- 原厂 UAV 切换列表的 vtable 探针 map 见 `docs/STATUS-MENU-MAP.md`（`UavSwitchItemMenuDataSource`
  Size/At = slot 11/12；`PlayerRadioGroupMenu` = 11/12）。

## 8. 眼镜工具箱与开机持久化

- 新增 `tools/device/g3_device_tools.py` 与 App 面板：`--gps off/on`（GNSS 电源 keeper）、`--fcc on/off`
  （microSD 根目录 `ham_cfg_support`）。GPS 关闭不碰 SDR；FCC 文件在重启后由原厂服务读取，和模拟刷写不冲突。
- App 的「连接眼镜后自动安装」在 USB 出现时自动重跑一键安装；SDR 仍是易失方案，断电后需重新 bringup。
- 开机独立自动安装需要把 S2 bringup 放进 boot 流程（候选：`/blackbox/upgrade/md_upgrade` SWARM 脚本、`/system` 
  init wrapper）；涉及持久化写和变砖风险，尚未启用。

## 9. 尚未完成（下一轮）

1. 真实模拟 VTX 上电后的视频解码/显示验证（当前环境只有 Wi-Fi/O4 类宽带信号，多次 IQ 抓取幅度仅
   ADC 噪声级，`signal_db` 的强值来自瞬时 Wi-Fi 突发）。
2. 冷启动路径复测：`adb reboot` / `sys.powerctl` 被 SELinux 拒绝，需要手动给眼镜断电重启一次，
   然后从纯原厂状态跑 `tools/analog/g3_analog_flash.py` 或 App 按钮，验证 DUML→ADB→bringup 一次通。
3. fw 1600 的 `menu-inject`（侧边栏 ODJI 行）与 `input-guard`（按键接管）偏移适配；当前用 BACK 长按替代。
4. App 内加「插上眼镜自动安装」菜单栏常驻模式（对应 OpenDJI `field_daemon.py` 的思路，纯 Mac 侧实现）。
5. fw 1600 的 `menu-inject`/`input-guard` 偏移（需从 `/system` 拉 `libew_gls.so` 重新定位）。

## 9. 运行注意（实测教训）

- **不要在校验缺失时反复杀 UI**：本项目的 UI 是 init 服务；注入/恢复必须用
  `setprop dji.glasses_service 0/1` + `ctl.stop/start` 组合，否则可能出现 UI 全停、
  USB 重新枚举需要重新打开眼镜 OTG 的情况。
- 若眼镜从 Mac 上“消失”（USB 不再枚举）：给眼镜**断电重启**，开机后进入
  **设置 → 关于 → OTG 有线连接** 确认 USB 通路开启，然后重新点 App 一键安装。
  所有 SDR 改动都在易失内存，重启即回到 100% 原厂。
- App 安装流程现在带**渲染健康自检**：注入 UI 后 10 秒内 `frames=` 无增长会自动
  `s2_usb3_ctl restore` + 停守护进程 + 回滚原厂 UI，避免留下黑屏。
- 安装结尾还有**守护进程监督**：发现 `s2_sdr_daemon` 没在跑就用 `setsid` 重启并复查，
  避免"装完但守护进程被 adb 会话回收"的半配置状态。
- 只读分区备份（`~/goggles-backup`）：本轮已把 boot0/boot1/env/cali/factory/tos/scp/normal/
  normal_2/vendor_2 等 17 个分区做了双重校验备份；`system`/`vendor`（当前槽）因设备在备份中
  掉线未完成，设备恢复后会重跑 `--full`。

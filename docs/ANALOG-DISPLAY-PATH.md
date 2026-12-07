# 模拟图传 → G3 屏幕显示通路（自研，2026-12-08）

目标：在 DJI Goggles 3（fw 01.00.1600）里，用内部 Sparrow2 射频模块接收
5.8GHz 模拟 FPV（FM-CVBS NTSC/PAL），把实时画面显示在眼镜屏幕上。

## 组成（全部不写分区，可逆）

| 层 | 组件 | 作用 |
|---|---|---|
| RF | `s2_sdr_daemon` + `fm_cvbs_demod.c` | Sparrow2 接收 → FM 解调 → NTSC/PAL 解码（颜色/同步/去噪/天线分集）→ 640×360 ARGB 画布 `sdr-canvas.bin`（HUD：频点/信号/锁定） |
| 注入 | `tools/device/g3inject.c` | permissive 下用 ptrace(SEIZE/INTERRUPT/GETREGSET) + 远程 `mmap`/`dlopen` 把 ODJI loader 注入**正在运行的原厂 dji_glasses**（原厂 UI 的显示与按键保持正常） |
| 显示 | `mod_analog_overlay.so` | 在 UI 进程内合并 dmabuf/ion VMA 找到扫描输出缓冲（fw1600：0x870000/stride 8192 或 0x7E9000/stride 7680），把 640×360 画布 **3 倍放大**写满 1920×1080 @30fps；`analog-on` 标志控制显示/退出 |
| 入口 | `mod_analog_switch.so` | 原厂「状态 → 切换 → 选择机型」列表末尾追加 **ANALOG** 行（改计数 + inline hook `At`），选中后写 `source analog/lock` 并打开 `analog-on` |
| 退出 | 长按 BACK（>1.2s） | 关闭 `analog-on`，向 event0 注入一次 BACK 让原厂 UI 重绘覆盖我们的帧 |
| 读屏 | `mod_screencap.so` + `tools/device/g3_screencap.py` | 从 UI 进程内部抓扫描输出帧（BGRA→PNG），用于不用 OTG 投屏的远程验证 |

一键安装：`tools/analog/install_analog_display.py`
- `--status` 查看状态
- `--show` 安装后立即显示模拟画面
- `--off` 退回原厂画面
- `--no-bringup` 只做 UI/显示部分（SDR 已就绪时）

自检（无需 VTX，彩色条验证显示链路）：
`tools/device/verify_analog_display.py`

## 已验证（有证据）

- Sparrow2 接收/解调/去噪/信道锁定（前期会话，`docs/ANALOG-FLASH.md`）；
- permissive + ptrace 注入运行中原厂 UI 成功，mods 加载、原厂按键/显示不变；
- 从 UI 进程内部可读到显示缓冲区（抓到的帧是眼镜在显示的画面：720p 环境场景）；
- 软件注入按键能到达 EW 输入系统（`CoreRoot_DriveKeyboardHitting` 收到我们注入的 code）；
- 3 倍放大 blit 数学正确（主机单测）；
- fw1600 扫描输出缓冲识别：合并 dmabuf VMA 后得到 0x870000 的整帧（stride 8192）。

## 未验证 / 阻塞点

- 眼镜 USB 被实验弄到 `adb offline`（需要用户断电重启），因此
  “overlay 真的把彩色条画到屏幕上”这一步还没跑最后的端到端验证；
- ANALOG 行点击后原厂 radio-group 的选择路径行为（可能覆盖我们的 onActivate），
  需要设备回来实测；备选入口是长按 BACK 直接切换模拟显示；
- 真实 VTX 画面（用户明天借到 VTX 后测）。

## 风险与回滚

- permissive 是写内核 `selinux_state.enforcing`（/dev/mem），**断电重启即恢复**；
- 不写 /system、/vendor、boot，不改任何分区；
- `tools/device/odji_restore.sh` 可恢复原厂 UI；`tools/analog/g3_analog_flash.py --restore`
  停 daemon 并还原;
- SDR bringup 是易失的（断电即回原厂射频状态）。

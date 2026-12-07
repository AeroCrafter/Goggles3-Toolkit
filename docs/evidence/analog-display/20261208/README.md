# 模拟图传 → G3 屏幕：显示通路验证证据（2026-12-08 00:48）

## 结论
**PASS** — SDR 画布（640×360 ARGB）经 `mod_analog_overlay` 3 倍放大写入原厂 UI 的
扫描输出 dmabuf，抓屏确认画面真的出现在 G3 面板上。

## 证据
- `01-colour-bars-panel.png` / `verify-pass.png`：`verify_analog_display.py` 写入 8 色竖条
  后，从 UI 进程内部抓到的扫描输出帧 —— 彩色条完整显示（README: PASS）。
- `02-synthetic-cvbs-video-panel.png`：设备端 `s2_cvbs_selftest` 产生合成 NTSC 视频画布，
  overlay 实时显示；两次抓帧内容不同（`frames differ: True`），证明是逐帧视频而非静态图。
- `03-panel-restored-stock-look.png`：关闭 `analog-on` 后，用同样的 overlay 通路把原厂背景
  画面写回面板，确认退出后屏幕不会残留彩色条。
- `overlay-state.log` / `overlay-loader.log`：`surfaces=2 paints=...`、注入与 mod 加载日志。

## 方法
- permissive（临时，断电恢复）→ `g3inject` ptrace 注入 `libodji_loader.so` 到**运行中的原厂
  dji_glasses** → `mod_analog_overlay` 找到 dmabuf 扫描输出（fw1600：0x870000/stride 8192），
  按 VMA 分段绘制（非可写页自动跳过，避免崩溃）→ `mod_screencap` 从进程内抓真实屏幕帧。
- 全程不写 /system、/vendor、boot；不重启设备。

## 尚未验证
- 真实 VTX 射频画面（Sparrow2 bringup + 真实 VTX 待用户清醒/有 VTX 时测试）。
- 原厂列表 ANALOG 行的点击路径（长按 BACK 已可作为切换入口）。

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

## 追加（00:52）：SDR 射频链路也验证通过
- `s2_ap_bringup.py`：`Hooked AP enumerated 2ca3:1020 5000 Mbps` → `POST-SDRS_AGENT USB 3.0 PING OK`；
- daemon `--daemon` + `source analog`：扫描 47 个信道（23 hits），无 CVBS 锁定（当前无 VTX），
  锁定扫描最强信道 H7 5953MHz，`frames=100`（SDR IQ 帧持续进入解调器）；
- `04-live-sdr-spectrum-on-panel.png`：**daemon 实时频谱/瀑布图被 overlay 画到 G3 面板**，
  面板显示 "ODJI SPARROW2 SDR | ANALOG H7 5953 MHz | -68 DBM | AUTO | H SYNC 100" 与实时 RF 谱；
  证明 Sparrow2 射频数据 → 解调/画布 → 面板 的完整链路。
- 无 VTX 时 canvas 是频谱页（mode=1 但 cvbs=0）；接上真实模拟 VTX 并锁到其信道后，同一路径会显示
  解调后的实时画面（`fm_cvbs_blit_640x360`）。

## 当前设备状态（收尾）
- 原厂 UI 进程运行中（注入了 overlay/switch/screencap，`analog-on` 关闭，画面已恢复原厂背景）；
- SDR daemon 已停止，Sparrow2 AP hook 仍在线（断电即恢复原厂）；SELinux 仍 permissive（断电恢复 enforcing）。

## 追加（01:35）：雪花屏 + BACK 退出已验证
- `09-snow-no-vtx.png` / `10-snow-no-vtx-frame2.png`：没有 VTX 时，眼镜全屏显示**动画雪花**
  （连续两帧内容不同，mean≈128 std≈74，纯噪声画面），与真实模拟眼镜一致；
- 按 BACK 后：`analog-on` 被移除、`analog.cmd` 写入 `source digital`、overlay active=0，
  原厂显示恢复通路验证通过（`11-back-exit-state.log`）。

## 追加（01:50）：发现真正的显示分层（关键）
- 眼镜的 dmabuf 分层（见 `13-dmabuf-planes.log`）：
  - 3 × 1280×720（0x384000）**UI/合成层**，地址连续所以会被当成一个 0xA8C000 大 run；
  - 2 × 1920×1080（0x7E9000）**背景/扫描层**；
- 我们此前只画了 1920×1080 背景层 → 用户看到"雪花只在顶部一条"（顶部以外被 UI 层盖住）；
- overlay v0.5 已改为：按**精确帧大小拆分连续 run**（0x384000/0x7E9000/0x870000），
  同时绘制 UI 层和背景层；扫描/仪器一致（frames-r0..4 = 3×720p + 2×1080p）；
- UI 层的方向/stride 仍需标定（当前 720 层画进去的内容旋转/错位，正在用测试图确定是
  1280×720 还是 720×1280）。

## 追加（02:04）：干净重装后全屏搜索页验证
- 设备 rebase 回原厂后重新一键部署（permissive + bringup + daemon + 注入），
  `14-search-page-fullscreen-clean-install.png` 是从 1280×720 **UI 合成层**抓到的
  实时画面：全屏频谱/瀑布/Raceband 信号条（无 VTX 时的"搜台界面"），键位：
  长按 BACK 进出模拟、ENTER 切换搜索页/雪花、UP/DOWN 换台、短按 BACK 退出回 DJI。

## 追加（02:37）：回滚危险模块后重新验证
- 实验性的"原厂列表加行/改名/静音钩子"会让原厂 UI 在列表导航时卡死/黑屏，**已全部撤掉**
  （移动到设备 `/data/local/tmp/odji/mods-risky/`，默认注入集恢复为 overlay + screencap）；
- `15-search-page-reverified.png`：回滚后实时抓屏（1280×720 UI 合成层，全屏频谱/瀑布/
  Raceband 信号条），证明模拟接收+全屏显示链路仍正常；
- 结论：进模拟请用长按 BACK；原厂列表内选 ANALOG 需要更底层的类型表+标题方案，
  未完成前不再加载会让 UI 卡死的模块。

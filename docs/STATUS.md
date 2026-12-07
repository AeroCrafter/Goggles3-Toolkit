# 项目状态（2026-12-08 03:00）

## 目标
在 DJI Goggles 3 原厂"选择设备"菜单里增加 **模拟图传** 选项（像选 O4/O3 一样），
选中后使用 G3 内置 Sparrow2 射频模块接收 5.8G 模拟图传（自研，不使用付费 Visor）。

## 已验证（有证据）
| 项目 | 状态 | 证据 |
|---|---|---|
| DUML 开 ADB / ptrace 注入 / SELinux permissive（易失） | ✅ | tools/device/*, docs/RECOVERY.md |
| Sparrow2 bringup + USB3 PING | ✅ | 多次实测 `POST-SDRS_AGENT USB 3.0 PING OK` |
| SDR daemon 扫频/频谱/瀑布/信号强度（真实射频） | ✅ | `docs/evidence/analog-display/20261208/14-search-page-fullscreen-clean-install.png` |
| 全屏显示（1280×720 UI 层 + 1920×1080 背景层） | ✅ | `15-search-page-reverified.png` |
| 长按 BACK 进模拟 / 短按退出回数字射频 | ✅ | overlay 日志 + 实机 |
| 雪花屏（无信号本地动画） | ✅ | `09-snow-no-vtx.png` 等 |
| 按键提示音静音 | ❌ 回滚（钩子会让 UI 卡死，待安全方案） |
| 原厂列表"模拟图传"行 | 🔧 代码已备（`mod_analog_row`），待设备恢复后验证 |
| 真实 VTX 出图 | ⏳ 等硬件 VTX 上电 |

## 当前阻塞
设备 adb offline（我在 UI 进程里做堆扫描导致 adbd 卡死）；**需要一次物理断电重启**。
重启后运行 `python3 tools/analog/post_reboot_recover.py --no-verify` 恢复稳定版，
再运行 `python3 tools/analog/prepare_row_test.py` 准备"模拟图传"行测试。

## 早上恢复步骤
1. 长按电源键关机 → 开机；
2. 双击桌面 **「G3模拟图传安装器」**（= post_reboot_recover）；
3. 告诉我"重启好了"；
4. 打开一次 状态 → 上 → 切换 → 选择机型；我验证第 11 行"模拟图传"并绑定动作；
5. 有 VTX 的话上电（任意 5.8G 频道）→ 验证真实画面。

## 为什么不用 Visor
付费闭源；破解安装器涉及侵权且有刷坏设备风险；我们已自研到"只差真实 VTX 信号"
的阶段，接收/解调/显示链路与原方案同架构且全部可逆（断电即回原厂）。

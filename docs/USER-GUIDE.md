# G3 模拟图传 · 自研版使用说明

## 一键安装（推荐）
桌面双击 **「G3模拟图传安装器.app」**，或双击仓库里的 `一键刷模拟.command`。

它会自动完成：
1. 等待眼镜 USB、必要时用 DUML 打开 ADB；
2. 临时 permissive（不写任何分区，断电即恢复）；
3. Sparrow2 内置射频 bringup（PING OK 后才继续）；
4. 启动 SDR daemon（模拟接收 + 扫描）；
5. 注入自研插件：模拟画面显示 / ANALOG 行 / 按键静音 / 抓屏 / 探针；
6. 启动看门狗：原厂 UI 重启后 20 秒内自动恢复全部插件。

## 眼镜上的操作（当前已验证）
| 按键 | 功能 |
|---|---|
| **长按 BACK 1.2 秒** | 进入模拟模式（无 VTX → 全屏搜索页；再按 ENTER 切雪花） |
| **ENTER 短按** | 搜索页 ↔ 雪花屏 |
| **UP / DOWN** | 换 Raceband R1–R8 频道 |
| **短按 BACK** | 退出模拟，自动切回数字射频（DJI O4 恢复正常） |
| 所有按键 | 提示音已静音（看门狗会在 UI 重启后自动恢复静音） |

搜索页内容：实时 5.8G 频谱、瀑布、各频道信号条、当前频率/信号强度/同步状态。

## 状态
- ✅ 内置 Sparrow2 接收链路（bringup/ping/真实扫频）已验证
- ✅ 全屏显示（1280×720 UI 层 + 1920×1080 背景层都绘制）
- ✅ 无 VTX 全屏搜索页 / 雪花屏
- ✅ 进出模拟 + 自动恢复数字射频
- ✅ 按键提示音静音（含看门狗自动恢复）
- 🔧 原厂"切换→选图传"列表里的 ANALOG 行：标题渲染字段仍在修（当前请用长按 BACK 进入模拟）
- ⏳ 真实模拟 VTX 出图实测：等 VTX 上电

## 排错
- **按键没反应/画面黑**：按一下 BACK 或任意键唤醒；插件 20 秒内自动恢复。
- **电脑上 adb 显示 offline**：长按电源键关机再开机，再双击安装器。
- **想回原厂**：直接关机重启即可（所有改动都是易失的；permissive 也会恢复）。
- 日志：眼镜内 `/data/local/tmp/odji/*.log`；电脑看门狗日志 `/tmp/odji_watchdog.out`。

## 安全
不写 /system、/vendor、boot 分区；SELinux permissive 只改内核内存，断电恢复；
Sparrow2 hook 为易失性，断电恢复原厂。原有 19 个分区备份在 `~/goggles-backup/`。

## 当前已知限制（2026-12-08 02:45 更新）
- **原厂"选择机型"列表里的 ANALOG 行：暂不可用**。
  原厂列表条目是数据源对象内嵌的 `MxBindableMenuItemData`，插入新行/改标题的实验会导致
  原厂 UI 在列表导航时卡死/黑屏，因此已从默认注入集中移除（实验模块在设备
  `/data/local/tmp/odji/mods-risky/`）。当前进模拟请用 **长按 BACK**。
- **按键提示音静音：暂不可用**（同类钩子会让 UI 卡死，已回滚）。
- 真实模拟 VTX 出图待实测：把任意 5.8G VTX 上电后运行
  `recon/venv/bin/python tools/analog/vtx_acceptance.py --minutes 5`
  或告诉我，我锁频抓真实画面。

## 稳定注入集
`mod_analog_overlay.so`（模拟画面全屏显示 + 按键进出模拟）+ `mod_screencap.so`（抓屏）。
看门狗 `tools/device/odji_ui_watchdog.py` 会在原厂 UI 重启后自动重新注入这两个模块。

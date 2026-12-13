# 项目状态（2026-12-12 更新）

## 当前主线：Analog RX 插件（Derek）已进入 App

- **已完成**：从 `FIVAHelper.exe` 解出Analog RX 插件载荷并打包进 `dist/Goggles3 Toolkit.app`
  （`ThirdParty/AnalogRX-Plugin` → `Contents/Resources/analog/plugin`）；App 侧「Analog RX 插件 ·
  Analog RX（Analog RX）」支持 安装 / 状态 / 切模拟 / 切回原生 / 设频点 / 恢复原厂（卸钩子）/
  彻底恢复；CLI `g3-analog --plugin-*` 可用；载荷 20 个文件 sha256 逐个校验，防篡改；
  `swift test` 覆盖离线校验与状态文案。
- **未验证**：真机端到端（当前没有眼镜连在 Mac 上）。下一步：接上 fw 01.00.1600（build 38460）
  的 G3 → `--plugin-status` → `--plugin-install` → 记录证据 → 验证两条恢复路径。
- **规格**：命令级安装/恢复/控制见 [ANALOG-RX-PLUGIN-SPEC.md](ANALOG-RX-PLUGIN-SPEC.md)；
  与自研路线的架构对比、复盘、下次逆向 Playbook 见
  [RETRO-ANALOG-RX-VS-DIY.md](RETRO-ANALOG-RX-VS-DIY.md)。
- **工具**：[tools/reverse/](../tools/reverse/README.md)（PyInstaller 解包、ipk 解包、
  流程与设备安全纪律）。
- **下载版已发布**（2026-12-13，v1.1.0）：`Analog RX Installer`（macOS，约 15 MB）
  与商店助手改名版（Windows，45.4 MB）统一命名后托管在 GitHub Releases：
  <https://github.com/AeroCrafter/analog-rx/releases/latest>
  - macOS `AnalogRX-macOS.dmg` sha256 `294bca9d7ac2a1143cf33ef720b5b29036d5e5bc0423333fd23d0ef9fcb37225`
  - Windows `AnalogRX-Windows.exe` sha256 `3ccddb00bc987cd8deb921bf6b9e7df60f8da9ce190b68bac5df0288618c6ddd`
  - 站点下载页（按钮直接下载文件，不跳商店）：<https://aerocrafter.me/projects/analogrx>
  - v1.1.0 含「插上 USB 自动刷写」、8 步进度 + 预检 chips、「彻底恢复」二次确认；
    Toolkit App 也有插件自动刷写开关。发布流程见 [RELEASE.md](RELEASE.md)；
  以后想改回自己域名直链再看 [DOWNLOADS-R2.md](DOWNLOADS-R2.md)。
- **参考研究**：Windows 的 OpenGoggles（MIT）机制与可借鉴点记在
  [OPEN-GOGGLES-STUDY.md](OPEN-GOGGLES-STUDY.md)（主线仍是 visor 插件）。

## 自研路线（内部 SDR 注入）现状

- 仍是**易失**方案：DUML ADB → permissive（写内核 selinux_state）→ ptrace 注入原厂 UI
  / SDR bringup → 断电即原厂。已验证到「无 VTX 雪花/搜索页/全屏显示」，
  原厂列表 ANALOG 行与真实 VTX 出图仍未收尾。
- 与Analog RX 插件**互斥**：App 检测到 `/vendor` 钩子时会自动停用自研一键安装。
- **路线已定（2026-12-12）**：Analog RX 插件为主线；自研保留为研究/回退工具链，不再投入新功能。
- **版权已确认**：朋友是 Visor 作者/开发者、用户是共同开发者，插件是自研产品，
  载荷可随 App 分发（见 `ThirdParty/AnalogRX-Plugin/NOTICE.md`）。
- **近期没有真机/不方便断电**：优先做离线能力（dry-run、载荷校验、状态文案、离线回放），
  真机验收等设备可用再排。

## 下一步（Mac 侧，不需要真机）

1. `--plugin-plan` / `--plugin-plan-restore(-full)` 离线 dry-run（已完成）；
2. 给 adb 调用做注入点/假 adb，离线回放 install→restore 的命令序列与失败分支；
3. App 首屏「Analog RX 插件已装 / 自研已注入 / 都没有」状态卡（当前只有按钮禁用+提示）；
4. `install → status → restore(hooks) → install → restore(full)` 幂等回归脚本；
5. 等设备可用时：`--plugin-status` → `--plugin-install` → 证据 → 两条恢复路径验收。

---

<details>
<summary>历史状态（2026-12-08 03:00，保留原文）</summary>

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

</details>

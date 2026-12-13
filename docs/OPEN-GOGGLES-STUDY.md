# 参考研究：OpenGoggles（Sluggy，MIT）— 与我们的 Analog RX / Visor 路线对比

> 样本：`openGoggles.zip`、`OpenGoggles-main.zip`（微信收到，2026-12）
> 本地解包：`/tmp/og/openGoggles`、`/tmp/ogmain/OpenGoggles-main`（只读参考，未入库）
> 上游：<https://github.com/morrob955/OpenGoggles> · 作者 **Sluggy** · MIT
> 本文只记录**学习点**；没有复制任何代码/二进制入库。
> 优先级说明：**我们的主线是 Visor 插件（Analog RX）**，本文是第二参考源。

---

## 0. 一句话

OpenGoggles 是「**用原厂 upgrade_test 保存命令做持久 root + 开机自恢复**」的 Windows 一键
方案，跑的是 OpenDJI 的易失 SDR 栈 + 自己的菜单/主题；我们的主线是「**用 visor 插件运行时
做持久安装**」的 macOS 一键方案。两者目标重叠，但**持久化机制、UI 形态、宿主平台**不同；
它最有价值的部分是 **Plug-and-play 的 UX 与自恢复/自重连思路**，以及**不写 /vendor 的
持久化备选方案**。

---

## 1. 它是什么（结构）

| 层 | 内容 |
|---|---|
| 启动器 | `Start OpenGoggles.bat`（找 Python 3.9+，`pip install pyusb pywebview`） |
| GUI | `app/goggles_gui.py`（pywebview + HTML/CSS，7 步进度、chips 状态、Console、自动重连） |
| Root | `app/enable_adb.py`：DUML 会话握手（VID 2CA3/PID 0020，IF4，EP 0x04/0x85）→ cmd_set 0x07 / cmd_id 0x64 → adbd；**临时** ADB，重启失效 |
| 持久化 | `app/persist.sh` 写进 `/cache/upgrade_test/`，利用原厂 `upgrade_test` 保存命令路径（`UP_INFO_BLK_UP_TEST_SAVED_CMD`）在**每次开机**重新执行：SELinux permissive（**先读 0x17B6648 校验字**）→ 自我重新武装（sleep 8 后写回触发器）→ 25 s 后替换 UI（LD_PRELOAD loader + mods，失败回退原厂 UI）→ 55 s 后**设备端自己重新挂 Sparrow2 hook**（`bringup_on.sh`，PC 不参与） |
| 模拟 | `analog_bundle/`：OpenDJI 的 `die_probe`/`s2_usb3_ctl`/`s2_sdr_daemon` + 自建 `s2_ap_hook.bin` + `bringup_on.sh` + mods（display_hook/input_guard/sdr_view/opengoggles）+ 主题 |
| 恢复 | "Unroot / Restore Stock"：停模拟、删文件、还原原厂 UI、拆开机触发器；断电重启清 RAM |
| 固件门 | 只支持 v01.00.1600（build 38460）；其他版本禁用按钮 |

关键点：**hook 只在 modem RAM，不写 modem flash**；持久性靠「开机重新注入」；`/cache` 被恢复
出厂/固件升级清掉后需要重装。

---

## 2. 与我们的 Analog RX（Visor 插件）对比

| 维度 | OpenGoggles | 我们的 Analog RX（Visor） |
|---|---|---|
| 持久化 | 原厂 `upgrade_test` 保存命令 + `/cache` 脚本 + 自恢复；不写 `/vendor` | `/vendor` 开机钩子（`ro.boot.json` → visor-gui）+ `/blackbox` 运行时；**写 `/vendor`** |
| SELinux | 每次开机 persist.sh 里 devmem 切 permissive（**读字校验后写**） | boot-prep 库按 `boot-permissive-pa` 允许的 build 在开机早期切；安装时也校验 |
| UI | 自建菜单替换原厂 UI（CHANNELS/SYSTEM/RADIO/PICTURE，多主题），重启 UI 进程 | **原生 UI 内**注册 source/菜单/OSD（goggles-ui 组件 + native_menu），不替换整个 UI |
| 射频 | OpenDJI 易失栈 + 自建 M7 hook + 设备端开机重挂 | visor 的 `libanalog_loader`（sealed patch + 原厂 modem 镜像校验 + S2 互斥） |
| 控制面 | GUI 直接 adb shell + 脚本；无 RPC | `pluginloaderctl` JSON-RPC + schema + 权限位 |
| 加固 | 自恢复 + 回退原厂 UI + 二次确认恢复 | opkg 收据/生命周期/启动次数上限/safe mode/签名准入 + 两档恢复 |
| 平台 | Windows（libusb0.dll + pyusb + pywebview） | macOS（原生 IOKit DUML + 原生 SwiftUI） |
| 许可 | MIT（含 OpenDJI MIT 组件） | 自研（与 Visor 作者共同开发） |

**结论**：持久化/UI/射频三条路都不同，不兼容也不该混装（都改开机路径会互相踩）。
我们的主线继续用 visor；OpenGoggles 的价值是 UX 与「无 /vendor 持久化」的备选思路。

---

## 3. 学到并已落地的（本次改动）

1. **Plug-and-flash（插上就刷）**：OpenGoggles GUI 就是「插上眼镜 → 点一次/自动检测」；
   我们把它变成默认行为：
   - 独立安装器：新增「插上 USB 自动刷写」开关（默认开），检测到 **build 38460 且未安装**
     的眼镜后自动跑完整流程（DUML 开 ADB → permissive → 推送 → `device_install.sh` →
     重启 → 验证 → 切模拟）；每次连接最多自动尝试 2 次、间隔 60 s，装好后不重复。
   - Toolkit App：插件区同样加「插上 USB 后自动刷写插件」开关 + 步骤进度。
2. **7 步进度 + 状态 chips**：安装器新增 8 步进度条（准备设备 / permissive / 备份 /
   推送 / 设备端安装 / 重启 / 等 ADB / 验证）和预检 chips（USB / ADB / Root / 固件 /
   载荷校验 / 已安装），对齐 OpenGoggles 的信息密度。
3. **破坏性操作二次确认**：「彻底恢复原厂」现在弹 `NSAlert` 确认（对齐它的 two-click confirm）。
4. **SELinux 读字校验**：我们 12-12 已在 Swift 里加了 `0x17B6648` 校验后再写；
   OpenGoggles 的 `persist.sh` 也独立用了同样做法（`V=$(busybox devmem 0x17B6648 32)`），
   互相印证这是该固件的正确姿势。
5. **固件门 UX**：检测到非 38460 时不再"点了才失败"，而是在状态/提示里明确说"不会自动刷写"。
6. **自恢复意识**：OpenGoggles 每次开机重新武装；我们的 visor 是 `/vendor` 钩子持久，
   不需要重挂，但**安装后等待 ADB 回来的 4 分钟窗口**已覆盖 visor 首次初始化——这条
   在真机验收时要重点确认（见下节）。

---

## 4. 暂不采用 / 只作为备选

- **`upgrade_test` 持久化路径**：和我们 visor 的 `/vendor` 钩子冲突（两套都会改开机行为），
  不能同时装。若将来遇到"某固件装不了 visor"的机器，可以把它当**独立备选方案**研究
  （需要 `/cache` 不被清、且固件 build 匹配）。
- **自建 UI 替换**：OpenGoggles 用自绘菜单替换原厂 UI；我们的插件走原生 UI 注册，
  更符合"保留原厂交互"的产品方向，不做替换。
- **Windows/OpenDJI 易失栈**：我们 Toolkit 里已有自研易失栈（研究/回退用），不需要它的。

## 5. 待真机确认（拿到眼镜后按顺序做）

1. `Analog RX Installer` 打开 → 插眼镜 → 确认自动刷写触发、进度到 8/8、自动切模拟；
2. 断电重启 → 确认插件仍生效（`/vendor` 钩子持久）→ App 里"切到模拟"可用；
3. 走一遍「恢复原厂（卸钩子）」→ 重启 → 确认回原厂 UI；再「彻底恢复」→ 重启 → 确认干净；
4. 若任一步失败：把安装器 Console 日志 + `docs/RELEASE.md` 的排查项一起留档。

## 6. 许可与引用

- 本文只做行为/架构层面的学习记录；未复制其源码或二进制。
- 若未来要复用其**代码片段**（MIT），需在 `THIRD-PARTY`/NOTICE 里保留
  `Copyright (c) 2026 Sluggy` 与 MIT 文本，并注明来源仓库链接。
- 其 `analog_bundle/` 里含 OpenDJI（MIT, LAP87）组件；我们仓库已独立 vendored
  OpenDJI（见 `ThirdParty/OpenDJI`），归属已记录，不交叉复制。

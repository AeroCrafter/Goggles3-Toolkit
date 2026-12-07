# 模拟图传 UX / 画质需求（2026-12-07 用户确认）

用户目标：像正常穿越机模拟图传那样显示画面（参考图 = 树/天空的彩色模拟画面，带雪花/颜色噪点），
在此基础上尽量降噪、信号可靠、一键搜台，并加入频谱页；**其余功能保持 DJI 原厂，新增功能在
交互和视觉上要像原厂自带的一样**。

## 需求清单与状态

| # | 需求 | 实现方式 | 状态 |
|---|---|---|---|
| 1 | 显示模拟图传画面（彩色，NTSC/PAL） | FM-CVBS 解调 → RGB 全屏叠加（sdr-view） | ✅ 链路已验证（合成 NTSC 真机出图） |
| 2 | 尽可能降低噪点 | 时域自适应降噪（3x3 平滑运动检测，静态像素强混合）+ 色度噪声被时域平均压制；可 `set-nr` 在线调参 | ✅ 已实现（host 测试噪声 -35%@强噪；真实 VTX 待测） |
| 3 | 接收靠谱、信号最好 | 双天线选择分集（每块选 RSSI 更强的 ANT2/ANT3，15% 迟滞防抖）+ 自适应 AGC/同步 | ✅ daemon v0.3（`ant=` 状态可见） |
| 4 | 一键搜频道自动对上 | `source analog`：47 频道全扫 → 锁最强 → 直接进解调；UI 侧一个按钮/列表项 | ✅ 底层已通（`g3_analog_flash.py --source analog`） |
| 5 | 多模拟 VTX 上电不干扰 | 扫台结果按信号强度排序，自动锁最强；用户可手动选频道；频谱页显示各频道占用 | 🚧 自动锁最强已有；"手动选 + 频谱" 见 6 |
| 6 | 实体按键查看频谱：各频段占用，红/黄/绿 | 新增频谱页：柱状/瀑布 + 占用分级色（绿=空闲/黄=弱占用/红=占用）；沿用 DJI 深色风格 | 🚧 设计阶段（见下） |
| 7 | 显示模拟、高清分别占用的频段 | 频谱页分区：5.8G 模拟段（A/B/E/F/R/H + 自定义）与数字图传(O4)占用着色区分 | 🚧 需要拿到 O4 链路当前信道（后续从原厂状态/数据总线读） |
| 8 | 模拟可选择频段区间 | 频谱页底部 Band 选择器（A/B/E/F/R/H/ALL），选中后只显示该区间 | 🚧 设计阶段 |
| 9 | UI 简洁、与原厂一致 | 深色背景、原厂字体/色板、最少文字；入口在原厂「切换无人机/图传」列表里加一行 ANALOG | 🚧 路线 A（见 UI-INTEGRATION-PLAN.md） |

## 画质细节（daemon v0.3，默认开启）

- 时域降噪：`fm_cvbs_set_nr()`，默认 `alpha=0.60, lo=8, hi=70`（luma 0..255）；
  运动检测用 3x3 平滑 luma，避免把噪声误判成运动；静区强平滑、运动边缘满帧更新，无拖影。
- 双天线选择分集：每个 capture 块比较 ANT2/ANT3 RMS，选强链解调（15% 迟滞），
  状态文件 `ant=` 可见；可选强制 `set-antenna 1|2`（1=ANT2, 2=ANT3）。
- 在线调参：`echo "set-nr 0|1 [alpha_x100] [lo] [hi]" >> /data/local/tmp/odji/analog.cmd`
  （例：`set-nr 1 70 10 90` 更强降噪；`set-nr 0` 关闭）。
- 后续可选：色度二维降噪（CNR）、多帧中值（对静止场景更强）、fade 平滑防切换闪烁。

## 频谱页设计草案（下一轮实现）

- 触发：沿用实体键 —— 建议 **短按 BACK** 打开/关闭频谱页（长按 BACK >1.2s 仍是 ODJI 菜单），
  或用户指定其它键。
- 布局（DJI 深色）：顶部标题 + 当前源/频率；中部 47 柱频谱，柱高 = RMS 强度，
  颜色分级：绿 = < -85 dBm（空闲）、黄 = -85..-70（弱/邻近）、红 = > -70（占用）；
  底部 Band 选择器行（A B E F R H ALL），选中后只画该区间；右上角标出 O4 数字链路占用段。
- 交互：旋钮/方向键移动光标选频道，短按确认 → 锁频（`set-mode analog band X ch N freq F`）；
  长按 BACK 关闭；不进入菜单时按原厂行为。
- 数据来源：daemon 持续把每频点 RMS 写入 `scan-results.txt` / 新增 `spectrum` 状态；
  原厂 O4 占用段后续从 dji 数据总线读取（待逆向）。

## 锁定策略（2026-12-07 与用户讨论后确定）

用户提议：**默认锁最强；频谱/频道列表可手动改选；飞之前可以锁定该频段**，避免飞行中别的
模拟图传上电把画面切走。这个方案是合理的，已按它实现：

1. **默认 LOCK**：`source analog` 只扫描一次 → 锁定最强频道 → 写 `lock=1`；
   守护进程**没有后台自动跳频逻辑**，之后别的 VTX 上电不会改变当前频率。
2. **手动改选即锁定**：`set-mode analog band X ch N freq F`（菜单/频谱页选台）会置
   `lock=1`；用户的选择永远优先于自动选择。
3. **主动重搜**：`rescan` 命令（或实体键/菜单触发）才重新扫描并锁最强；`unlock` 解除锁定
   （仅表示允许后续自动操作，当前固件不会自行重搜）。
4. 状态文件新增 `lock=1|0`，App/UI 可显示"已锁定"。

### 风险点与缓解

| 风险 | 说明 | 缓解 |
|---|---|---|
| 同频道两台 VTX | 物理上无法分离，信号会叠加 | 频谱页看占用、起飞前错开频道；同频道只能换台 |
| 飞行中误触重搜/频谱 | 重搜会在扫描期间短暂改变调谐 | `rescan` 只由用户主动触发；建议飞行中不按 BACK；后续可接飞控 armed 状态自动禁用 |
| 频谱页自动刷新 | 每 ~12s 重扫一次（页面打开期间），会短暂重调谐 | 只在频谱页显示时刷新；关闭页面立即回到锁定频道（`render_canvas` 视频） |
| 信号丢失 | 不自动跳频，画面雪花/丢图 | 这是可预期行为（比自动跳频安全）；落地后手动 rescan |

**建议最终交互**：默认锁定；频谱页显示 `LOCKED` 标识；频道列表/频谱页点选即锁；
"重新搜台"只由用户主动触发（实体键或菜单）。飞行中是否要禁用重搜（接飞控 armed 状态）
待定。

## 待用户确认

1. 频谱页触发键用 **短按 BACK** 可以吗？还是想用别的实体键？
2. 自动搜台默认"锁最强"；如果有多个 VTX 同时上电，自动搜台是锁最强，还是先弹列表让你选？


## 2026-12-07 晚间进展（第 12 轮）

- 频谱页已实现并入 daemon：8 band × 8 ch、绿/黄/红占用、band 标签、当前频道标记、
  深色 DJI 风格；`spectrum on|off|band X` 命令 + 短按 BACK 注入命令（sdr-view）。
  截图：`docs/evidence/spectrum-page/spectrum-page.png`。
- LOCK 语义已实现：`source analog`/手动选台 → `lock=1`，无后台自动跳频；
  `lock`/`unlock`/`rescan` 命令，状态文件 `lock=`。
- VTX 验收脚本 `tools/analog/vtx_acceptance.py` 已就绪（明天有 VTX 直接跑）。
- **注意**：反复 kill/重启注入的 `dji_glasses` 可能导致眼镜整体重启（今晚发生过一次）。
  明天测试前先断电重启一次，安装/注入只做一遍，避免飞行前反复折腾 UI。


## 2026-12-07 深夜：投屏与调试共存的讨论

用户希望"实时画面（投屏）不占用 USB 调试通道，最好走 Wi-Fi 芯片，或在调试时自动切换"。

- 本机固件里 OTG 投屏依赖 **RNDIS 网络接口**（stock USB 组合 = rndis,mass_storage,bulk,acm），
  而 ADB 模式（acm,adb）没有 RNDIS，所以两者互斥。
- 但 `persist.sys.usb.config` 现在被设为 **rndis,mass_storage,bulk,acm,adb**：若该组合在
  重启后生效，则 USB 上可**同时**提供 RNDIS 投屏通道 + ADB 调试通道 → 无需 Wi-Fi。
  需重启验证。
- Wi-Fi 方案：眼镜有 Wi-Fi 芯片（固件更新/图传分享用），但没有公开的本地投屏输出接口；
  要把画面送出去仍需要先在眼镜进程内拿到显示帧（正是当前注入难点），Wi-Fi 不会绕过它，
  只能作为后续（反向 DJI 手机投屏协议）备选。
- 智能切换：App 侧可检测当前 USB 接口集合，自动选择"投屏可用/仅调试"模式；若组合共存
  验证失败，则退化为"一键重启到对应模式"的引导。


## 投屏（LiveView）链路实测（2026-12-07 23:13）

手动跑 App 内置接收器确认了 USB 投屏链路：

```
RNDIS INITIALIZE confirmed: standard response of 52 bytes.
RNDIS active; resolving the remote Ethernet address via ARP.
ARP confirmed: goggles responded from 192.168.60.2.
LiveView subscription sent.
USB read ended (0xe00002ed).
LiveView: 14 UDP packet(s), 0 video, 0 bytes H.264.
```

结论：USB/RNDIS 通道 + LiveView 订阅都通了，但眼镜端没有推送 H.264 视频——
需要在眼镜里打开 **图传分享 / Share Liveview（USB 实时画面分享）**，并保持眼镜上有实时画面。
诊断脚本：`tools/liveview-diag.sh`；证据：`docs/evidence/liveview/`。


## 投屏开启步骤（官方 Goggle3 LiveView 项目文档确认，2026-12-07）

来源：https://github.com/knpuma/goggle-3-liveview （MIT，Goggle 3 LiveView 官方仓库）
与 https://knpuma.github.io/goggle-3-liveview/

1. USB 数据线连接电脑，眼镜开机；
2. 眼镜：**设置 → 关于 → OTG 有线连接**（OTG Wired Connection）开启；
3. **分享 LiveView**：**把 5D 按键向后拨**，打开状态菜单，启用 "liveview sharing to a
   mobile device via Wi-Fi"（图传分享到移动设备）。注意：**虽然设置名字写着 Wi-Fi，
   视频实际是通过 USB 传给电脑的**，电脑不需要连眼镜的 Wi-Fi；
4. 没有连接飞机时：保持 **设置 → 相机（Camera）→ 高级相机设置 → 相机画面录制
   Camera View Recording** 开启，配合 OTG 和 LiveView sharing。

这解释了手动诊断里"眼睛回了 14 个 UDP 包但 0 个视频包"：LiveView 分享开关没打开。

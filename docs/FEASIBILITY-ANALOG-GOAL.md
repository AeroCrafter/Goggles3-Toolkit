# 目标可行性评估：在 G3 本机直接选 Analog、搜台、出画面

日期：2026-12-07。目标：不接外置模拟接收模块，在 DJI Goggles 3 本机菜单选择 Analog 模式，自动扫描 5.8G 模拟图传频道，图传上电后直接在眼镜屏幕出画面。

## 1. 已被公开证据证明的事实

### 1.1 硬件具备条件（FCC 认证）

型号 TKGS3，FCC ID `SS3-TKGS323`。认证报告列出两路 SDR 前端：

- 2.4GHz SDR：2400–2483.5 MHz，带宽 1.4 / 3 / 5 / 10 / 20 / 40 / 60 MHz；
- 5.2 / 5.8GHz SDR：5150–5250 MHz、5725–5850 MHz，10 / 20 / 40 MHz；
- 数字图传调制：OFDM（QPSK / 16QAM / 64QAM）；
- 另有 Wi-Fi 802.11a/b/g/n/ac、Bluetooth 5.0、2.4G GFSK、GNSS。

认证备注原文：“SDR means specific defined radio and cannot change radio specification via software/firmware by end-users”——这是监管口径；实际射频链路的频点、带宽、解调方式由软件配置，参考实现已经证实可以被改写。

### 1.2 第三方已跑通同样的思路（Visor）

公开报道与演示（Dronewatch、DronPro、Oscar Liang 实测）一致：

- Visor 复用眼镜**既有射频硬件和天线**，把 SDR 前端重编程为 5.8G 模拟 FM 视频接收机，无需外置接收机、转接器或焊接；
- 菜单里选 “Analogue” → 先落噪点 → 眼镜自动扫频段 → 锁定后出画面；演示了模拟接收中的自动天线选择；
- 实测平均延迟约 20 ms，25 mW 下 700–800 m 干扰水平与 RapidFire 专用模拟眼镜相当；
- 已知瑕疵：模拟路 DVR 偶发卡顿；数字 ↔ 模拟切换约 10–20 秒；模拟模式下不自动休眠，可能耗电；
- 分发方式：付费插件（Analog VRX，报道价格 60–80 美元），需 Visor Companion 配合，**仅支持固件 v01.00.1600**；可通过官网卸载或恢复出厂 + 重刷官方固件还原。

结论：**“在 G3 本机收模拟图传”在硬件和原理上成立**，不是空想；难点全部在软件侧。

## 2. 我们仓库已有的资产

| 资产 | 状态 | 位置 |
|---|---|---|
| Mac 侧 USB 数字投屏链路（RNDIS UDP 9003 H.264） | 可用 | `G3USBReceiver` |
| 模拟基带解码核心（交错 CS8 I/Q → Y4M，PAL/NTSC） | 合成样本 + PySDR 实录 NTSC 校验通过 | `AnalogVideo`、`g3-iq-decode` |
| USB 枚举与私有端点只读探测 | 完成，结论见 `RECON-USB.md` | `G3USBProbe` |
| Companion 静态逆向（DUSS 原语、云端中继、眼镜端路径） | 完成，见 `RECON-COMPANION.md` | — |
| 官方固件模块解包尝试 | 卡在加密边界，见 `RECON-FIRMWARE.md` | — |

现有解码核心只能处理**离线/回放 I/Q**，接不进真机射频；Mac 侧 USB 通道也拿不到原始 I/Q（`RECON-USB.md` 已确认）。

## 3. 阻塞点（按优先级）

1. **固件主模块加密**：1600 主模块 `ZV90` 用未公开的轮换 UFIE 密钥加密，公开工具链解不开；无法从固件里定位射频驱动、频点控制接口和模拟接收代码，也无法直接改本机 UI。
2. **射频控制接口未知**：眼镜端读哪个驱动节点、哪块接收缓冲、怎么写频点/带宽/天线选择，需要拿到插件 bundle 或眼镜端文件系统才能确定。
3. **参考实现是闭源付费 bundle**：模拟 SDR 解码、搜台、UI 全部在眼镜端插件归档内；公开 Companion 安装包不含任何模拟业务逻辑（`RECON-COMPANION.md` 第 47 行）。
4. **DUSS 握手/bootstrap 尚未复现**：Companion 证明出厂固件的私有批量通道可被外部程序认领并暂存、拉起 bootstrap shell，但握手帧格式、鉴权与暂存校验还没有在真机上只读复现。
5. **版本绑定**：Visor 与本目标都只对应 1600；不要升级固件，也不要在眼镜上刷写未验证镜像。

## 4. 可行路线对比

| 路线 | 做法 | 能拿到什么 | 门槛 / 风险 |
|---|---|---|---|
| **B. 分析 Visor 插件 bundle** | 注册账号、取得插件后，在 Companion 安装/更新时抓 USB 分片流量或云端下载，还原 USTAR 归档，解包看射频访问方式 | 直接参考实现：驱动节点、频点配置、模拟解调与 UI 调用链；可对照我们的 `AnalogVideo` 解码核心移植 | 需要账号与已购插件；插件可能二次加密/校验；只做静态分析，不在眼镜上写回 |
| **C. 复现 DUSS bootstrap 拿 shell** | 按 Companion 还原的原语复现握手，在 1600 机上拉起 `/system/bin/sh`，枚举 `/system`、`/vendor`、`/blackbox` 的驱动与节点 | 真机文件系统与射频接口一手信息；可验证 IQ 缓冲入口 | 协议帧格式需进一步逆向；任何写操作都有风险，先只读枚举；bootstrap 鉴权可能随版本变 |
| **A'. 等待明文固件流出** | 等 1600 已解包镜像或新泄露密钥，再检索射频/模拟相关符号 | 完整基带与 UI 源码级线索 | 不可控，周期长 |
| **外挂 SDR 旁路（非本机方案）** | 外置 SDR 接收模拟视频，Mac 解码后走现有 USB 数字链路推回眼镜显示 | 不碰眼镜固件；复用现有投屏链路 | 不符合“本机直接选 Analog”的目标，且需要额外硬件；仅作兜底演示 |

## 5. 建议的推进顺序

1. **先做 B**：成本最低、信息密度最高。拿到插件归档后，优先回答三个问题——射频节点路径、频点/带宽写入接口、模拟解调在 ARM 侧还是基带侧。
2. **并行准备 C**：继续静态逆向 helper，把 DUML/DUSS 帧头、长度、校验、序号和 `stock.*` 原语的字节布局固化成文档；真机阶段先只发只读身份/读命令，不触发 staging 与 bootstrap。
3. **接口对齐后再移植**：把 `AnalogVideo`/`g3-iq-decode` 的鉴频、行场同步逻辑搬到眼镜端运行环境；先跑通离线 I/Q 回放，再接真机缓冲。
4. **UI 与搜台**：射频通路验证通过后，再做本机模式选择与自动扫频道；这一步依赖前两步的接口结论。

## 6. 安全与约束（延续当前侦察基线）

- 只读优先：不点击 Assistant 的升级/降级，不对私有端点写命令，不刷写、不降级眼镜；
- 分析产物只放 `recon/`（已 gitignore），仓库代码改动保持 `swift test` 通过；
- 眼镜保持 1600；任何后续真机操作先列命令清单、区分只读/写，再执行；
- 本评估基于 2026-12-07 的公开资料与本地样本；固件、插件协议可能随版本变化。

## 7. 参考来源

- FCC 测试报告：`https://fccid.io/SS3-TKGS323/Test-Report/Test-Report-2-4G-SRD-WLAN-GFSK-7183119.pdf`
- Dronewatch 报道：`https://www.dronewatch.nl/2026/12/06/softwarehack-voegt-analoge-fpv-ontvangst-toe-aan-dji-goggles-3/`
- DronPro 报道：`https://dronpro.cz/blogs/dronzona/dji-goggles-3-visor-analogove-fpv`
- Visor 官网：`https://visor.technology/`
- 仓库内侦察：`docs/RECON-USB.md`、`docs/RECON-COMPANION.md`、`docs/RECON-FIRMWARE.md`

# Analog RX 插件（Derek）vs 自研路线：架构对比、复盘与下次做法

> 日期：2026-12-12
> 样本：`FIVAHelper.exe`（SHA256 `3ccddb00…8c6ddd`，45,367,738 B，PyInstaller 6.x / Python 3.12）
> 目标设备：DJI Goggles 3（`e3t_zv902`，`ro.build.version.incremental=38460` / fw 01.00.1600）
> 本文配套：命令级规格 [ANALOG-RX-PLUGIN-SPEC.md](ANALOG-RX-PLUGIN-SPEC.md)、可复用工具 [tools/reverse/README.md](../tools/reverse/README.md)

---

## 0. 一句话结论

**我们和Analog RX 插件解决的是同一个问题（在 G3 里跑模拟图传），但工程定位不同：**
我们做的是「**在运行中的原厂 UI 上打补丁**」的一次性方案，他们做的是「**在开机链路上
插一个插件运行时**」的平台方案。
前者上手快、可逆（断电即原厂），但不可持久、状态不可枚举、每加一个功能都要再打一个 `.so`；
后者前期投入大，但一旦成立，安装/持久化/UI/显示/控制/恢复全都是平台提供的能力，
新功能只是加一个声明式插件（`plugin.json` + `lib*.so`）。
这次逆向最大的收获不是「他们用了什么 trick」，而是**他们把哪些东西做成了平台边界**。

---

## 1. 这次真正装进 App 的是什么

从 `FIVAHelper.exe` 里解出来的设备端载荷（详见 spec §3、§8）：

| 组件 | 版本 | 作用 |
|---|---|---|
| `pluginloader-core` | 0.3.239 | 运行时内核：`pluginloaderd`、`pluginloaderctl`、生命周期/服务/模块/shim 管理器、显示 lease、签名与准入、boot 脚本 |
| `pluginloader-goggles-ui` | 0.3.192 | 原厂 UI 侧的 `libgoggles_ui.so` 组件 + 主题资源 + `native_menu/native_osd/native_widgets` 接口 |
| `pluginloader-analog-video` | 0.3.119 | Analog RX 本体：`libanalog_loader.so`（S2 射频准备）+ `libanalog_video.so`（解调/显示/菜单/扫描） |
| `pluginloader-bulk` | 0.2.22 | USB bulk 通道的路由模块（替代/复用原厂 DUSS 路由） |
| `pluginloader-log-tcp` | 0.1.11 | 设备端日志 TCP 服务（调试设施） |
| `pluginloader-standard` | 0.3.239 | 元包（依赖组合） |

运行时的落点：

- `/blackbox/system/visor/` —— opkg 安装的运行时树（`bin/`、`lib/`、`libexec/`、`share/`、`var/`）；
- `/vendor/default.prop` —— 追加 `ro.boot.json=/vendor/lib64/visor-gui.json`（开机注入入口）；
- `/vendor/lib64/` —— `libvisor-boot-prep-*.so`、`libvisor-gui-boot-*.so`、`visor-gui.json`、`visor-default.prop.stock`；
- `/data/local/tmp/g3ai/` —— 安装暂存（含原厂 `default.prop` 备份）。

App 侧的实现映射见 spec §9：载荷在 `ThirdParty/AnalogRX-Plugin/`，构建时进
`Contents/Resources/analog/plugin/`，安装/控制/恢复由 `Sources/G3AnalogCore/AnalogRXPlugin.swift` 完成。

---

## 2. 两套方案的架构对比（先看这张表）

| 维度 | 自研（本仓库 2026-12-07~08） | Analog RX 插件（Analog RX / visor 内核） |
|---|---|---|
| **持久化** | ❌ 人为放弃：/system 有 dm-verity，`disable-verity` 在本机 bootloader 不生效 | ✅ `/vendor` 开机钩子 + `/blackbox` 运行时 + 服务包装，不改 /system |
| **进程模型** | ptrace 注入**运行中的**原厂 `dji_glasses`；或手动 `setsid` 起第二个（显示/DSP 初始化坏） | 包装 **init 启动的**原厂服务（service wrapper + LD_PRELOAD 计划），插件跑在真正的 init 进程里 |
| **UI 集成** | inline hook EW vtable（`Size`/`At`）往列表塞 ANALOG 行 + 全屏 overlay 菜单 | 替换/扩展 `goggles-ui` 组件，用 `native_menu/native_osd/native_widgets` 注册原生菜单、OSD、工具栏 |
| **显示** | 合并 dmabuf/ion VMA 找扫描缓冲，按实测 stride（8192/7680）直接写像素；1280×720 UI 层 + 1920×1080 背景层 | `display_lease`（flock 独占）+ 画面代次（generation）+ `direct_canvas_v1` / `row_canvas_v3` / row budget API，申请显示会话再画 |
| **射频** | 自研 `s2_ap_hook_g3.bin` 打进 Sparrow2 AP ITCM（0x51000）+ SHARERAM，`s2_usb3_ctl` 触发；易失 | `libanalog_loader.so`：校验原厂 modem 镜像（`/vendor/modem_firmware/sparrow2/za530_pro/{ap,cp,dsp,scp,pwr,l1c}.img`）→ 应用**带签名的 sealed patch** → `gpio0` 复位 → `/dev/.pigeon_bringup_done`；有「另一个 S2 reader/writer 正在占用」互斥与 durable PENDING 状态 |
| **解调/解码** | 设备端 `s2_sdr_daemon`（FM-CVBS → 640×360 ARGB 画布）→ overlay 进程 3× 放大 | 设备端 `g3_live_decoder.cpp`（行预算 `G3_DECODER_ROW_BUDGET_US`、`NO_SKIP`、`rows_dropped` 计数）→ 直接进 display session |
| **控制面** | 文件命令：`analog.cmd` / `key.cmd` / `analog.status`，无版本、无 schema、无权限模型 | unix socket JSON-RPC（`{v,id,method:"command.invoke",...}`），命令有 JSON Schema、权限位（READ_ONLY / MUTATING / CONFIRM / SERIAL / PRIVILEGED / WEB_SAFE / DESKTOP_SAFE），`pluginloaderctl list` 自描述 |
| **状态机** | 文件标志（`analog-on`、`analog-switch-on`…），谁先写谁赢，异常状态要靠人肉判断 | `pluginloader-lifecycle` 的 staged/refresh/enable/disable/remove + `var/state/enabled/*` + 包收据 + `recovery_pending` + 启动次数上限 + safe mode |
| **USB 组合** | ADB 与投屏互斥，切模式靠人（DUML/OTG/存储模式） | `visor-device-access` 统一管 `sys.usb.config`（`rndis,mass_storage,bulk,acm[,adb]`），持久 ADB 授权、失败回滚、boot 就绪探测 |
| **调试设施** | `adb shell tail` 日志 + `mod_screencap` 抓帧 + 证据 PNG | `log-tcp` 模块流式日志、`diagnostics.export`、编译期 `PL_ANALOG_DIAGNOSTICS`、状态文件带版本头（`AVSTATE1`）、`toolbar/display` 自描述 JSON |
| **打包/准入** | 仓库里一堆 `.so` + Makefile + 脚本；无版本、无依赖、无签名 | opkg + 6 个 ipk（带 `Depends`/`conffiles`/`postinst`）；`plugin.json`（ABI/目标设备/固件/依赖/命令）、`runtime.plan`、`runtime-38460.admit` 固件准入、`etc/keys/*` + `pluginloader-elf-signature` + `visor-sealed-installer` + capability 文件 |
| **恢复** | 脚本 + 19 个分区备份；permissive 断电即恢复 | 两条命令级路径（hooks / full），先验哈希再写，运行时树可整体删除；`visor-removal`、`safe-mode` |
| **分发** | 本机 App / 仓库 | 商店（账号/授权码/审批/安装窗口）+ Windows 本机助手 + PC-link 安装能力 |

---

## 3. 逐层解读：他们怎么成立、我们当时卡在哪

### 3.1 持久化：持久 ≠ 改 /system

**我们**在 12-07 的结论是：「`/system` 是 dm-verity，`adb disable-verity` 在本机 bootloader
不生效；要在 init rc 里加 `LD_PRELOAD` 必须改 `/system`，所以持久化路走不通」，于是
转成"每次开机重新注入"的易失方案（`docs/FLASH-PLUGIN-PLAN.md` 的路线修正）。

**他们**绕开了 `/system`：

1. `/vendor` 是**普通 ext4**（不是 dm-verity），permissive 下 `mount -o remount,rw /vendor` 后可写；
2. 持久面只放「**开机会被谁读**」的最小钩子：`/vendor/default.prop` 加一行
   `ro.boot.json=/vendor/lib64/visor-gui.json`，再放两个 boot 库；
3. 真正的运行时放在 `/blackbox/system/visor/`（数据分区，可写），由 boot 库在开机早期拉起；
4. 原厂 UI 的服务启动通过 **service wrapper / preload shim** 挂上（见 3.2），
   同样不需要改 `/system/etc/init/*.rc`。

> **教训**：判断"能不能持久化"时，要枚举**所有**可写面（`/vendor`、`/blackbox`、`/data`、
> 各分区挂载属性）和**所有**开机读入点（`ro.*` 属性、`*.json` 配置、boot 库、init 的
> `on property:` 触发），而不是只盯着"改 rc"这一条。我们当时把"持久化 = 改 /system"
> 这个错误等式带进了路线决策，代价是后面所有工作都必须易失。

### 3.2 进程模型：包装 init 的服务，而不是注入/替换它

**我们**踩过的两个坑（`docs/RECOVERY.md`、`docs/FLASH-PLUGIN-PLAN.md`）：

- `setsid` 手动起第二个 `dji_glasses`：进程能跑、vtable 能 patch，但**显示/DSP 初始化不完整**
  （`ss_dsp_framework_init`、`duss_event_create_client failed`），overlay 和菜单不可见；
- 注入运行中的原厂进程：能用（ptrace + 远程 `dlopen`），但**脆弱**——注入阻塞会把 UI
  主线程停住导致 adbd 挂死，`kill -9` UI 会触发整机重启；而且每次重启都要重来。

**他们**的解法是把"加载时机"提前到**init 启动原厂服务的那一刻**：

- `/vendor` 提供 boot-prep 库 → 在开机早期完成 SELinux permissive 配置
  （`etc/boot-permissive-pa`：扫描范围 `0x17B0000`+65536，允许 build `29020,35808,38460`）
  和 `ro.boot.json` 注入；
- `pluginloader-gui-boot` 在 GUI 进程已经起来后（读 `/proc/<pid>/exe` 确认是
  `/system/bin/dji_glasses`）执行 `lifecycle prepare-boot`、`service capture`、等待
  `gui-adopted` 标记，再按 `run/preload/*.list` **重启/激活其他服务**并加载模块；
- `pluginloader-shim-manager` 把 shim 库 bind-mount 成 `/vendor/lib64/libpluginloader-shim.so`，
  `service-wrapper/descriptor` 让原厂服务以带 `LD_PRELOAD` 的方式 exec——
  **display/DSP 是在真正的 init 环境里初始化的**，所以没有我们那个问题。

> **教训**：原厂 UI 不能"替代"，只能"包一层再让它自己跑"。谁初始化了显示/DSP/看门狗，
> 谁就必须是最终跑 UI 的那个进程；外挂进程永远补不回来。

### 3.3 显示：先拿所有权，再画

**我们**：直接扫 `dmabuf/ion` 的 VMA 找扫描输出缓冲，按实测 stride（`0x870000`/8192、
`0x7E9000`/7680）写字；能出画面（彩色条/雪花/搜索页证据都在 `docs/evidence/`），但
每次固件变化、缓冲布局变化、分辨率/缩放变化都要重新试，且和多画面（UI 层 vs 背景层）
抢同一个 buffer。

**他们**：把"谁能画"变成一个显式资源：

- `display_lease.h`：`run/display-session.lock` 上 `flock(LOCK_EX)`，文件有 inode/uid/mode
  元数据校验，关闭 fd 即释放（不开新路径就不能抢）；
- `display_session` 有 **generation（画面代次）**：申请时拿一个 32 位十六进制代次，
  `display.background` / `display.foreground` / `display.generation` 都绑这个代次，
  退出时「精确退役这一代」；状态 JSON 里直接有 `plane_ready`、`video_order`、
  `foreground_order`、`content`、`lifecycle`；
- 画布走 `direct_canvas_v1` / `row_canvas_v3` / row budget（解码器每行预算
  `G3_DECODER_ROW_BUDGET_US`，`rows_dropped` 计数）——**按行交付，和解码器节流一体**。

> **教训**：和"猜测内存布局"相比，"**申请一个带代次/租约的显示资源**"让多人/多模块
> 同时画变得可判定。我们自研时把显示当"内存"处理，他们把它当"资源"处理。

### 3.4 UI：不要 hook 列表，提供一个菜单/OSD 注册接口

**我们**：在 EW vtable 上 inline hook `Size`/`At`，往「状态→切换→选择机型」列表追加
ANALOG 行，选中回调再写命令文件；同时另做一套 overlay 菜单（长按 BACK）。
这条路能成，但每次 UI 重建/列表对象变化都可能崩（我们因此回滚过多次，见
`docs/STATUS.md` 的"已回滚"项）。

**他们**：`pluginloader-core` 提供 `native_menu.h` / `native_osd.h` / `native_widgets.h` /
`native_gui.h` 头文件（SDK），`goggles-ui` 组件在 UI 侧提供宿主；analog-video 只是在
`plugin.json` 里声明命令，并在 UI 里注册 toolbar（`toolbar.describe/model/options/event`）
和 OSD。`goggles-ui` 的 `libgoggles_ui.so` 是**被 preload 进原厂 GUI 的组件**——
也就是说他们选择"在 UI 内部提供正规接口"，而不是从外部改数据源。

> **教训**：hook 是**最后手段**；先问"有没有可能提供一个宿主侧接口"。哪怕要写一个
> 自己的 UI 组件（`libgoggles_ui.so`），也比逐版本猜 vtable 便宜。

### 3.5 射频：同一件事，工程化差距最大的一层

**我们**（`docs/ANALOG-FLASH.md`）：自研 `s2_ap_hook_g3.bin`，bringup 时**先校验**
`do_system_init[omc_init]` 槽（G3 `0x894` 期望 `0000a625`），再写 Sparrow2 AP ITCM
`0x51000` + SHARERAM，`s2_usb3_ctl` 触发 PING，守护进程从 USB3 bulk 读样本做 FM-CVBS。
优点：完全可控、易失（断电即原厂）；缺点：全在内存里，没版本、没签名、没互斥、没恢复状态机。

**他们**：`libanalog_loader.so` 的字符串证据（spec §1、§5）显示它在做：

- 读原厂 modem 镜像路径 `/vendor/modem_firmware/sparrow2/za530_pro/{ap,cp,dsp,scp,pwr,l1c}.img`
  和校准 `/cali/sdr/nvram/{rf_nvram,share_info,amt}.bin`、`pigeon_current_type`；
- 校验后应用 **sealed patch**（`sealed patch authentication/hash`、`patch header/size`、
  `verify-stock`、`flash`、`hardware write close`、`/system/bin/sha256sum`）；
- `gpio0` 复位、`/dev/.pigeon_bringup_done` 完成标记；
- 「**another S2 reader/writer is active**」互斥锁 + `.s2.lock` 文件；
- `AVSTATE1` 状态文件（带版本头）+ `recovery_pending`：在 `analog-video.status` 里
  能读到 `held`、`phase`、`configuration_applied`、`worker_running`、`recovery_pending`。

> **教训**：同样是"改 S2"，差别不在技术点，而在**所有权管理**（互斥/锁）、
> **完整性**（签名/哈希/原厂校验）、**状态机**（代次/pending/恢复）和**可观测性**
> （状态 JSON 一次说清）。这三样我们都是在事故之后才补（备份、watchdog、恢复脚本），
> 而对方是设计进去的。

### 3.6 控制面：文件命令 → JSON-RPC + Schema + 权限位

**我们**：`echo 'set-mode analog band A ch 1 freq 5865' >> analog.cmd`，守护进程轮询；
`key.cmd` 发按键；`analog.status` 读状态。原型期很快，但：
没有版本、没有参数校验（**这次真机前的离线校验就抓到了频点范围不一致**：
自研注释/代码允许 4000–6000 MHz，设备 schema 是 5470–5945 MHz）、没有权限边界。

**他们**：`pluginloaderctl invoke <command> '<params-json>'`，命令从插件 manifest 注册
（analog-video 注册了 13 个命令：status / configuration.set / source.set / input.key /
display.* / toolbar.* / source.resume / source.stop），每个命令有**输入/输出 JSON Schema**
和 flags（`READ_ONLY`、`MUTATING`、`CONFIRM`、`SERIAL`、`PRIVILEGED`、`WEB_SAFE`、
`DESKTOP_SAFE`）。`pluginloaderctl list` 可以列出全部命令。schema 里还能带
`x-visor.capability`（如 `visor.source-menu.v1`、`visor.display-session.v1`），
把 UI 菜单、显示会话这类能力也变成可声明的。

> **教训**：控制面**先设计再实现**；哪怕只是本机两个进程，也值得一个带 schema 的
> JSON 接口——它同时解决了参数校验、权限、自描述和可测试性。文件命令只配原型。

### 3.7 USB：把「组合」做成策略，而不是切来切去

**我们**：ADB 模式下 OTG 投屏不可用；切模拟/数字、开 ADB/开存储模式都要人操作，
`G3USBReceiver` 自己实现了 RNDIS/ARP/UDP 用于控制，但和 ADB、投屏是互斥的。

**他们**：`visor-device-access` 一个 broker 管 `sys.usb.config`：

- 目标组合 `rndis,mass_storage,bulk,acm[,adb]`，用 `ffs.adb`、`ffs.bulk1/4/6` 这些 function；
- 有**持久 ADB 授权**（`/dev/.visor_adb_authorized.new`、`etc/adb.conf`）和
  `temporary / persistent / persistent-disable / disable / boot` 五个子命令；
- 变更失败会 **rollback**，还会检测"usb changed during capability scan"、
  "boot readiness did not settle" 这类竞态。

> **教训**：USB 组合是**全局策略问题**，不是"这个模式下用哪个功能"的局部问题。
> 我们每次实验都在切模式，等于每次都手动改全局策略，既慢又容易留下不一致状态。

### 3.8 调试设施：能观测，才敢改

**我们**：tail 日志 + 抓帧 + 证据 PNG，出问题靠事后脚本；
**他们**：`log-tcp` 模块（设备端日志走 TCP）、`diagnostics.export` 命令、编译期
`PL_ANALOG_DIAGNOSTICS` / `PL_ANALOG_LATENCY_PROBE`（release 可关）、状态 JSON 里
`rows_dropped` / `prepared_mhz` / `pending_*` 等一应俱全，且 `pluginloaderctl list`
能把命令表直接问出来。

> **教训**：**先修观测，再改功能**。我们历史上三次 `adb offline`（`docs/RECOVERY.md`）
> 本质都是"改的时候没有观测、改完才发现设备失联"。

### 3.9 打包/准入/安全：把"能不能装"写进文件

**他们**：

- opkg 包（`control` 有 `Depends` / `conffiles` / `postinst`），安装走 `--force-reinstall
  --force-overwrite`，装完写 `var/opkg/status` 和 receipts（`device_install.sh` 注释明确说：
  **不要直接拷文件树**，否则开机卡在 gui-worker runtime-prepare）；
- `plugin.json` 声明 ABI、目标设备（`zv902`）、固件（`38460`）、依赖、命令、健康超时；
- `runtime.plan`（PLR1）描述运行时，`runtime-38460.admit` 是**固件准入清单**；
- `etc/keys/{authorization,core,packages}.pub` + `pluginloader-elf-signature` +
  `visor-sealed-installer` + `pc-link-install.capability`（`enabled=1`）；
- `pluginloader-boot` 有 **boot-attempt 上限（>2 次进 safe mode）**、`enter_safe_mode()`
  只回滚「确实被 Visor 激活过」的服务（注释：**never restart an untouched stock DJI service**）。

> **教训**：把「能不能装/能装到哪台/装坏了怎么办」变成**文件里的声明**（manifest/admit/
> safe mode），而不是散落在脚本里的 if。我们这次也在 App 里加了固件门、哈希校验、
> boot 前备份，但要承认是"被教育后补的"。

### 3.10 分发与商业：插件是产品的一部分

商店侧（`app.js` + helper）：注册/授权码/审批/安装窗口/风险告知/任务队列，
插件安装是「本机助手 + 云端作业」；我们的自研是一条 CLI + 一个 App。
这不是技术优劣，而是**定位差异**：我们做的是研究工作台，他们做的是可分发的产品。
对研究工作的启示：如果目标是"给朋友/用户用"，就要从第一天考虑安装器、版本、回滚、
风险告知——这次 App 化（`安装 Analog RX 插件` + 两档恢复）就是补这一课。

---

## 4. 我们当时的判断：哪些对、哪些错、信息缺口在哪

### 对的地方

- **可逆优先**：只写内核内存/易失载荷、不写分区，事故时断电即恢复——这条底线救了多次
  （`docs/RECOVERY.md`、`docs/FLASH-PLUGIN-PLAN.md`）。
- **先验证最小闭环**：DUML 开 ADB → permissive → 注入 → PING → 扫频 → 出画，
  证据都留了（`docs/evidence/`）。
- **自救脚本化**：`post_reboot_recover.py`、`morning_recover.sh`、`odji_restore.sh`、
  watchdog、19 分区备份——这些让实验可以持续。
- **失败就回滚稳定集**：mods 白名单/回滚记录（git log 里多次"Roll back crash-prone …"）
  说明我们有意识地缩小爆炸半径。

### 错的地方

1. **把"持久化"等价于"改 /system"**：没有系统盘点可写面与开机读入点，直接放弃了持久化，
   导致后面所有能力（UI/显示/控制）都建立在易失层上，复杂度指数上升。
2. **在唯一设备上做高风险实验**：UI 进程内堆扫描、在 UI 里 fork 自测、无超时的远程调用，
   三次 adb offline / 整机重启。**没有"设备租约/一次一变/实验前基线快照"的流程**。
3. **用 hook 解决架构问题**：显示靠猜 stride、菜单靠 hook vtable、控制靠文件标志——
   每个都是"先让它动起来"，没有在第二个功能出现时抽接口。
4. **版本化缺失**：载荷是仓库里的 `.so` + prebuilt，没有版本号/依赖/清单/签名；
   出问题时无法回答"上次能用的到底是哪一版"。
5. **文档滞后于事故**：`RECOVERY.md` 是事故后写的；这次在实现**之前**先出 spec，
   效果立竿见影（离线检查抓出频点范围和 SELinux 写入校验两个坑，enforcing 下不盲写）。
6. **信息/协作缺失，而不是"闭源"问题（事实修正）**：`docs/STATUS.md` 当时写的
   "为什么不用 Visor：付费闭源、破解侵权"是**当时的误判**——这次已确认：朋友就是 Visor
   的作者/开发者，用户是共同开发者，Analog RX 插件就是自研产品的一部分。真正的问题是我们
   在 12-07 没有把"用现成运行时"当成一个选项（信息不对称 + 各自为战），于是另起了一套
   易失方案。教训：**先盘清"我们自己/合作方已经有什么"，再决定造不造轮子**；
   同时对第三方（哪怕暂时拿不到）保持"研究其架构、不照抄代码"的习惯。

### 信息缺口（当时不知道，所以判断错）

- 不知道 `/vendor` 可 remount rw 且能被开机 `ro.boot.json` 机制利用；
- 不知道"服务包装 + preload 计划"能在 init 进程里注入而不破坏 DSP 初始化；
- 不知道官方 modem 镜像/校准路径 + sealed patch 是 S2 的正式 bringup 面；
- 不知道 USB 组合可以作为策略 broker 统一管理（而非模式互斥）。

---

## 5. 从这次学到的东西（10 条工程原则）

1. **平台 > 补丁**：第二个功能出现时，就该把"加载、生命周期、显示、控制、状态"抽成平台边界。
2. **持久化先枚举可写面**：`/vendor`、`/blackbox`、`/data`、属性、配置、boot 库、
   init 触发点，一个都别漏；"不能改 /system" ≠ "不能持久"。
3. **不要替代 init 启动的关键进程**：包装它、让它自己跑，保住显示/DSP/看门狗。
4. **资源化一切共享物**：显示用 lease + generation，S2 用互斥锁 + 所有权，USB 用组合 broker。
5. **控制面先设计**：JSON-RPC + schema + 权限位 + 自描述命令表；文件命令只给原型。
6. **状态机是可靠性的一半**：pending / generation / recovery_pending / 启动次数 / safe mode。
7. **写操作统一闸门**：固件/设备准入 → 读目标值校验（哈希/内核字/build）→ 备份 →
   原子替换 → 回读验证 → 失败回滚。
8. **先修观测再生产**：流式日志、诊断导出、状态 JSON、命令列表，缺一个都会在事故时加倍付费。
9. **打包/分发是产品的一部分**：ipk/manifest/admit/签名/授权/风险告知/安装器。
10. **版本与证据可追溯**：样本 SHA256、组件版本、每条结论的证据等级（反汇编/字符串/未验证）。

---

## 6. 下次逆向/调研的 Playbook（可执行）

### 6.1 先定义产出物（不要边逆边改设备）

开始前写清目标：要的是 **spec / 能装 / 能控 / 能复现 / 能回滚** 中的哪些，以及验收标准。
本次目标（"把Analog RX 插件打包进 App"）明确，所以产出是"载荷 + 安装器 + 规格"三件套，
没有在真机上调参——这是对的。

### 6.2 取样与解包（本次已验证的路径）

1. 拿宿主安装器（FIVAHelper.exe）→ `tools/reverse/pyinstaller_extract.py` 解出 1087 个条目；
   先读 `engine/**/*.py` 与 `scripts/*.sh`（90% 的编排逻辑在这里）；
2. 载荷 ipk → `tools/reverse/ipk_extract.py`（macOS `ar` 会静默失败，必须用这个）；
3. 每个工件记 SHA256 + 版本 + 依赖，生成 `manifest.sha256`；
4. 本机留一份**只读样本 + 提取产物**（本次 `/tmp/plugin/root`），报告里引用相对路径。

### 6.3 按顺序读什么

1. 声明式：`plugin.json`、`runtime.plan`、`runtime-<build>.admit`、`security.conf`、
   `capability`、schema JSON —— 得到设备/固件/依赖/命令/权限的全景；
2. 设备端脚本：`device_install.sh`、boot/preload 脚本 —— 得到"怎么装、开机会跑什么"；
3. 编排层 Python：`install()/_select()/reset()/status()` —— 得到命令序列、超时、判据；
4. 二进制 strings：路径/环境变量/错误文案/状态字段 —— 推断状态机与边界；
5. 反汇编/反编译：只对上面推不出的点做定点确认（本次没有需要 Ghidra 的地方）。

### 6.4 怎么验证（优先级从低风险到高风险）

1. 静态：哈希/清单/schema 校验（App 内置 `--plugin-verify` 就是这一层）；
2. 离线：用合成输入跑解码（`g3-iq-decode`、彩色条自测）；
3. 半自动：`--plugin-status`、`pluginloaderctl list`、`log-tcp` 只读观测；
4. 真机写操作：一次一变 + 回滚就绪 + 基线快照（build/getenforce/进程/挂载/vendor 哈希）。

### 6.5 安全边界（写进脚本，不靠自觉）

- 不盲写硬编码地址：先读值校验（SELinux 字 `0x17B6648` 只接受 `0x01000100/0x01000000`；
  `do_system_init` 槽校验；`default.prop` 哈希）；
- 覆盖 `/vendor` 前必须有可信原厂副本（设备 `/data/local/tmp/g3ai` 或 App 内置）；
- 先 permissive 再写、写完恢复 enforcing、`sync` + 回读；
- 重启用 `sysrq` 前必须 permissive（我们已在 Swift 安装器里修过这个坑）。

### 6.6 产出物模板（本仓库现有范式）

- `docs/*-SPEC.md`：命令级 + 证据位置 + 风险/未决；
- `ThirdParty/<vendor>/`：载荷 + `manifest.sha256` + `NOTICE.md`（来源、宿主 SHA256、版本、归属）；
- `Sources/*`：Mac 侧实现 + 离线校验 + 状态；
- `tools/reverse/`：可复用解包/校验工具；
- `Tests/`：能离线跑的校验（载荷、常量、状态文案）；
- `docs/STATUS.md`：每轮更新"已验证/阻塞/下一步"。

### 6.7 反模式（这次遇到/历史踩过）

- 直接 `ar x` / 老版 pyinstxtractor（静默失败，白花时间）；
- 只读二进制不看声明式文件（spec/admit 里早写明了固件和命令）；
- 在唯一设备上边逆边改；
- 把"文件标志"当协议；
- 结论不标注证据等级，后面自己都分不清"确认过"还是"猜的"。

---

## 7. 操作流程反思（事故 → 规则）

| 历史事故/现象 | 根因 | 新规则 |
|---|---|---|
| `kill -9 dji_glasses` → 整机重启 | 不知道有看门狗 | 永远不 kill UI；重载 mod 用新文件名注入新 loader 副本 |
| 注入时远程 `dlopen` 阻塞 → adbd 卡死 | 无超时、在 UI 线程跑阻塞操作 | 注入工具必须有超时 + detach（已修）；不往运行 UI 注入会 fork/阻塞的 mod |
| UI 进程内扫 `/proc/self/mem` → adb offline | 高风险读操作在唯一设备上 | 禁止在 UI 进程做堆扫描；这类实验先做离线/mock |
| 并行会话互相改 SELinux / 重启 UI | 无设备租约 | 同一时间一个会话操作设备；写 lease 文件 |
| mods 加入后 UI 卡死/菜单崩溃，反复回滚 | 没有"稳定集/实验集"边界 | 默认只装稳定集；实验 mod 走 feature flag，单独验证 |
| 状态不一致（文件标志残留） | 控制面是文件 | 逐步迁移到带 schema 的状态/命令接口 |
| 记忆/文档滞后 | 只在事故后写 | 每轮收工更新 STATUS；结论带证据等级 |

---

## 8. 已落地到本仓库的改动（这次）

- `ThirdParty/AnalogRX-Plugin/`：载荷 + 安装/参考脚本 + `manifest.sha256` + `NOTICE.md`；
- `scripts/build-app.sh`：打包进 `Contents/Resources/analog/plugin/`；
- `Sources/G3AnalogCore/AnalogRXPlugin.swift`：安装/状态/切换/频点/两档恢复 + 载荷校验；
- `Sources/Goggles3Toolkit/AnalogPanel.swift`：Analog RX 插件 UI 区块；检测到插件钩子时自动停用自研易失路线；
- `Sources/G3Analog/main.swift`：`--plugin-*` CLI；
- `Tests/G3AnalogCoreTests/`：载荷哈希/防篡改/恢复常量/状态文案；
- `docs/ANALOG-RX-PLUGIN-SPEC.md`：命令级规格 + App 侧实现映射；
- `tools/reverse/`：`pyinstaller_extract.py`、`ipk_extract.py`、`README.md`（流程 + 安全纪律）；
- `README.md`：Analog RX 插件一节 + CLI 用法。

## 9. 已拍板的路线与待办（2026-12-12）

**已确认（见 §10）：** 朋友是 Visor 作者/开发者、用户是共同开发者；主线 = Analog RX 插件，
自研只保留工具链；近期没有真机、也不方便断电重启；下一步只做 **Mac 侧安装/控制**。

### Mac 侧 backlog（不需要真机，按顺序）

1. **离线验收**：`--plugin-plan` / `--plugin-plan-restore(-full)` dry-run（本次已完成）+
   载荷防篡改测试 + 状态文案测试（已完成）；
2. **离线回放/模拟设备**：给 `AnalogInstaller` 的 adb 调用做注入点（或用一个假 adb
   脚本）跑 install/restore 的完整命令序列，断言每条命令、顺序、失败分支——没有真机也能
   把"命令级契约"锁住；
3. **App 首屏状态卡**：把「Analog RX 插件已装 / 自研已注入 / 都没有」做成明确状态与下一步引导，
   避免用户误点（当前已做按钮禁用与提示，还需要更醒目的汇总）；
4. **恢复回归脚本**：`install → status → restore(hooks) → install → restore(full)` 的
   幂等脚本（先离线，设备可用时直接跑）；
5. **等设备可用时**（优先级最高的真机项）：
   `--plugin-status` → `--plugin-install` → 记录证据 → 两条恢复路径验收；
6. 若以后要写自己的插件：先读 `pluginloader-core/include/pluginloader/*.h` 与
   `pluginloaderctl list`，按 manifest/ABI/命令 schema 的方式加功能，不要再用文件标志。

### 不再是主线（仅保留）

- 自研易失注入不再投入新功能；保留 `tools/analog`、`tools/device` 作为研究/回退工具链；
- 若将来还要动自研：控制面迁 JSON+RPC、显示学 lease/generation、持久化学 /vendor 钩子
  （对应 §3 的各层）。

## 10. 已确认的决策（2026-12-12，替代原来的开放问题）

| 问题 | 结论 | 影响 |
|---|---|---|
| 版权/授权关系 | **朋友是 Visor 作者/开发者，用户是共同开发者**；Analog RX 是自研产品 | 载荷可随 App 分发；`NOTICE.md` 按共同署名/授权更新；不再把"用 Visor"当侵权风险 |
| 路线定位 | **Analog RX 插件为主线，自研只保留工具链** | 自研不再投新功能；App 以Analog RX 插件安装/控制/恢复为核心 |
| 实验条件 | **近期拿不到眼镜、不方便断电重启** | 不安排真机写操作；先做 dry-run/离线回放/状态卡；真机验收排到设备可用时 |
| 下次目标 | **只做 Mac 侧安装/控制** | 不继续深挖 pluginloader 二进制；把 Mac 侧契约、UI、恢复流程做扎实 |

仍然开放、但不阻塞的事：

1. 载荷里的 `libanalog_loader.so` 的 S2 bringup 是否**逐次开机加载**（对应持久性/寿命风险）
   ——等设备可用时用 `pluginloaderctl list` + `log-tcp` 观测即可确认；
2. 「恢复原厂」的最坏情况演练（只卸钩子 vs 彻底恢复）需要一次真机断电；
3. 商店侧（授权/安装窗口/风险告知）与本仓库 App 的分发边界，后续需要对齐。

---

## 附录 A：证据索引

| 结论 | 证据位置 |
|---|---|
| 安装 9 步 / 超时 / 判据 | `docs/ANALOG-RX-PLUGIN-SPEC.md` §2（对应 `engine/g3ops.py:316-439`） |
| 设备端安装脚本行为 | spec §3（`payload/scripts/device_install.sh`） |
| ipk 组成/依赖/版本 | spec §4；`tools/reverse/ipk_extract.py --meta` |
| 控制接口/命令 schema | spec §5；`pluginloader-core/.../include/pluginloader/pluginloader.h`、`.../lib/plugins/analog-video/plugin.json` |
| 恢复（hooks/full） | spec §6（对应 `G3Reset/reset.py`） |
| 风险 R1（硬编码内核地址） | spec §7；本次 Swift 已按 G3Reset 做法加读字校验 |
| boot 集成/服务包装/safe mode | `ipk-inspect/.../libexec/pluginloader-boot`、`pluginloader-gui-boot`、`pluginloader-core/.../include/pluginloader/hook.h` |
| display lease/generation | `.../include/pluginloader/display_lease.h`；`libanalog_video.so` 状态 JSON 字符串 |
| USB 组合 broker | `visor-device-access` strings（`sys.usb.config`、`ffs.adb/ffs.bulk*`、`temporary/persistent`） |
| S2 sealed patch / 互斥 | `libanalog_loader.so` strings（`sealed patch authentication/hash`、`another S2 reader/writer is active`、`/vendor/modem_firmware/sparrow2/za530_pro/*.img`、`gpio0`） |
| 自研侧历史决策/事故 | `docs/FLASH-PLUGIN-PLAN.md`、`docs/RECOVERY.md`、`docs/ANALOG-DISPLAY-PATH.md`、`docs/STATUS.md` |
| 自研显示/UI 实现 | `docs/ANALOG-DISPLAY-PATH.md`、`docs/UI-INTEGRATION-PLAN.md` |

## 附录 B：状态/命令对照速查

| 能力 | 自研（我们的） | Analog RX 插件 |
|---|---|---|
| 装 | `g3-analog --install` / App「一键安装模拟接收」 | `pluginInstall` / App「安装 Analog RX 插件」 / `g3-analog --plugin-install` |
| 状态 | `analog.status` 文件 + `AnalogInstaller.status()` | `pluginloaderctl invoke analog-video.status` + `pluginStatus()` |
| 切模拟 | `echo "set-mode analog …" >> analog.cmd` | `invoke analog-video.source.set '{"selected":true}'` |
| 切数字 | `echo "set-mode digital" >> analog.cmd` | `invoke analog-video.source.set '{"selected":false}'` |
| 调频 | `analog.cmd` 里写 freq（4000–6000 注释范围） | `invoke analog-video.configuration.set '{"frequency_mhz":5470..5945}'` |
| 菜单/按键 | `key.cmd` + overlay 菜单 | `invoke analog-video.input.key` + UI toolbar/native menu |
| 恢复 | `g3-analog --restore` / App「恢复原厂」（易失，断电也恢复） | `pluginRestore(full:)` / App 两档按钮（持久，需显式恢复） |
| 调试 | adb tail + screencap + 证据 PNG | `log-tcp`、`diagnostics.export`、状态 JSON |

## 附录 C：术语

- **visor / pluginloader**：Analog RX 插件使用的设备端插件运行时（`/blackbox/system/visor`）。
- **plugin.json / runtime.plan / admit**：插件声明、运行时计划、固件准入清单。
- **sealed patch**：带认证/哈希的 S2 固件补丁（`libanalog_loader.so`）。
- **display lease / generation**：显示所有权锁 + 画面代次，防止多模块抢画。
- **safe mode / boot-attempt**：启动失败计数超限后停用 Visor，保持原厂。

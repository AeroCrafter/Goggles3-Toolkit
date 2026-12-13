# Analog RX 插件：安装/恢复/控制规格（从 FIVAHelper.exe 逆向）

> 本文是对 `FIVAHelper.exe`（Windows 单文件 PyInstaller 包）的**只读逆向规格**，
> 目标读者是准备用 Swift 在 macOS 上重写同一套「设备端安装 / 恢复 / 控制」逻辑的工程师。
> 所有命令、路径、超时、哈希、失败判定都直接来自解包后的源码/脚本/二进制，引用位置写在括号里
> （`engine/g3ops.py:316-439` 这种格式指解包目录 `/tmp/plugin/root/` 下的相对路径与行号）。
> 标注「推断」的内容表示没有找到直接代码证据，仅根据上下文/字符串推断。

---

## 0. 来源与版本

### 0.1 样本

| 项 | 值 |
|---|---|
| 原始产物 | `FIVAHelper.exe`（Windows x64 单文件，PyInstaller） |
| 解包目录 | `/tmp/plugin/root`（本次分析只读使用，未修改） |
| 打包方式 | PyInstaller onefile，`meta.json` 列出 1087 个归档条目，含 `PYZ.pyz`（4,311,893 B） |
| Python | 3.12（`python312.dll`；`__pycache__/*.cpython-312.pyc`） |
| 入口脚本 | `alpha_helper`（Tkinter 桌面伴侣程序，标题 `Analog RX G3`，默认服务端 `http://127.0.0.1:8090`） |
| 设备编排层 | `engine/g3ops.py`，模块内 `VERSION = "1.1.0"` |
| 设备工具目录 | `engine/G3-Analog-Installer`、`engine/G3Reset`、`engine/G3Flasher`、`engine/driver`（DJI USB 驱动） |
| 分析时间/环境 | 2026-12-12，macOS，只读 |

`alpha_helper` 只是本地 launcher（字符串里可见 `SERVER`、`http://127.0.0.1:8090`、`--driver-setup`、
`driver_install`、`plugin-driver-install.txt`），真正与眼镜打交道的是 `g3ops.py` 里的 `DeviceOps`。

### 0.2 三个子工具的分工

`g3ops.py` 自己只做「编排」，底层原语全部复用子工具：

| 子工具 | 复用方式 | 关键文件 |
|---|---|---|
| G3-Analog-Installer | 直接 `import g3core`（USB/DUML/ADB 原语）+ 推 payload + 调 `device_install.sh` | `g3core.py`、`g3tool.py`、`scripts/*.sh`、`payload/` |
| G3Reset | **进程内** `importlib.import_module("reset")` + `core.Session`（打包版没有系统 Python，不能起子进程） | `reset.py`、`core.py`、`vendor_stock/default.prop` |
| G3Flasher | 子进程 `python -u engine.py burn --index N`（仅源码版）；打包版只能靠安装版助手 | `engine.py`、`core.py` |

`g3ops.DeviceOps.ok_tools()` 要求这 4 个路径存在：`G3-Analog-Installer/g3core.py`、
`G3-Analog-Installer/payload`、`G3Flasher/engine.py`、`G3Reset/reset.py`（`g3ops.py:86-94`）。

### 0.3 目标设备（写死在代码里的判据）

| 项 | 值 |
|---|---|
| 机型 | DJI Goggles 3（内部代号 **ZV902**） |
| 固件 | **01.00.1600**，`ro.build.version.incremental == 38460`（唯一允许值，Mac 侧与设备侧各校验一次） |
| DJI 版本号 | `ro.dji.build.version = 10.00.67.17` |
| USB 身份 | VID `0x2CA3` / PID `0x0020`，控制接口 **IF4**，class/subclass/protocol `255/67/1`，端点 OUT `0x04` / IN `0x85` |
| ADB 序列号 | 重启后可能变，不能长期缓存（`g3ops.py:409-419`） |

### 0.4 组件版本矩阵（随包发布的 ipk / 工具）

| 组件 | 版本 | 说明 |
|---|---|---|
| `pluginloader-core` | 0.3.239 | visor 运行时核心（daemon、ctl、shim、lifecycle、opkg） |
| `pluginloader-standard` | 0.3.239 | 元包（data.tar 为空），负责 enable 标准组件 |
| `pluginloader-goggles-ui` | 0.3.192 | 原厂 GUI 注入组件（`libgoggles_ui.so`） |
| `pluginloader-bulk` | 0.2.22 | DUSS/bulk 路由模块 |
| `pluginloader-log-tcp` | 0.1.11 | 日志 TCP 模块 |
| `pluginloader-analog-video` | 0.3.119 | **Analog VRX 插件本体** |
| `opkg` | 0.10.0+git（字符串 `opkg version 0.10.0+git`） | aarch64 ELF，payload 和 core ipk 里的是同一个文件 |
| 设备端 ADB | `engine/G3-Analog-Installer/tools/platform-tools/adb.exe`（8,659,608 B） | **Windows 版**，Swift 版要换成 Darwin adb 或自带 platform-tools |

### 0.5 关键源码文件哈希（用于「我读的是哪一版」）

| 文件 | 大小 | sha256 |
|---|---|---|
| `engine/g3ops.py` | 39,053 | （见 §8.3） |
| `engine/G3-Analog-Installer/g3core.py` | 11,622 | `1d6a53b99ca2e5bcdbc647856f6ff43c2f38614e016982bd67d4ce92bff5721b` |
| `engine/G3-Analog-Installer/g3tool.py` | 9,683 | `af03cba8e755303f7831b5e10851ddea1ee0fbf61f162bf5390055ba4e82105c` |
| `engine/G3Reset/core.py` | 13,298 | `ed341d867e95bac679b521356c45d4de75c31dc2e284bdedc944bd46789537a8`（与 G3Flasher/core.py **完全相同**） |
| `engine/G3Reset/reset.py` | 21,581 | `d634f55f6c84017c0da9e6b779e9dd4e2852f250b2f833e962f9b3095124554e` |
| `engine/G3Flasher/engine.py` | 33,507 | `0c355ce1bbce1f0cf826d4c7ca0287451005945f8b9c5758d9ec9b0b68db6f4b` |

### 0.6 复现/核对用的命令

```bash
# ipk 是 ar(1) 包：debian-binary + control.tar.gz + data.tar.gz
file payload/ipk/*.ipk
mkdir -p /tmp/plugin/ipk-inspect/<name> && cd $_
tar -xf <file>.ipk                       # bsdtar 可直接解 ar；GNU ar 的成员名带尾斜杠
mkdir control data && tar -xzf control.tar.gz -C control && tar -xzf data.tar.gz -C data

# 从二进制里挖协议/字段
strings -a bin/pluginloaderctl
strings -a lib/plugins/analog-video/libanalog_video.so | grep -E '^\{"type"'
nm -D share/gui-boot/libvisor-boot-prep.so   # 导出 visor_boot_prepare_v1
objdump -d lib/libpluginloader-shim.so       # 核对 enabled 标记的 stat 判据
```

### 0.7 一句话总览

Analog RX 做的事：在 **build 38460** 的 G3 上，先用 DUML 打开 ADB → 把 15 个 payload 文件推到
`/data/local/tmp/g3ai` → 在设备上跑 `device_install.sh`（用 opkg 装 5 个 visor ipk，补 boot 配置/
启用标记/预载计划，再往 `/vendor` 写 5 个开机注入文件）→ 重启 → 用
`pluginloaderctl invoke analog-video.*` 切换/调频/读状态。恢复则是把 `/vendor` 那 5 个文件撤掉
（必要时连 `/blackbox/system/visor` 运行时一起删），让 `ro.boot.json` 不再指向 visor 的 JSON。

---

## 1. 设备前置条件

### 1.1 USB / DUML 通道

- 设备枚举：VID `0x2CA3`、PID `0x0020`；只认 **IF4**（`bInterfaceNumber=4, class=255, subclass=67,
  protocol=1`），且该接口必须正好有两个批量端点 `0x04`(OUT)/`0x85`(IN)，两者的 `wMaxPacketSize`
  必须相等且在 `(64, 512)` 之内；**64 表示 USB 全速（12 Mbps）**，原厂代码把 64 当作「太慢」
  直接拒绝（`g2-recon/.../goggle_cast/usb_transport.py`，`g3core.list_units()` 里则只要求 packet 非空）。
- Windows 上必须装 DJI 的 libusb0 驱动（`libusb0_device.dll` 5.0.0.7，落在 `System32`），
  代码会**校验 DLL 哈希**：`d2c16bd7c7fb2344408259fd083c8fdbeda3b096b8c9d07e48848e99fc2c3743`
  （`g3tool.py:29-30,159-175`）。本包里也带了驱动安装文件 `engine/driver/`
  （`libusb0_dji.dll`/`.sys`/`dji_bulk.inf`/`DJI_BULK.cat`），由 `alpha_helper` 的 `--driver-setup`
  以 UAC 提权安装。
- **macOS 不需要驱动**：同一个 GoggleCast transport 文档明确写着 macOS 上 vendor 接口不绑定内核驱动，
  直接用 libusb-1.0（`brew install libusb`）claim IF4；Linux 用 udev 规则
  （`g2-recon/vendor/goggles-cast/dji-goggles-cast-main/goggle_cast/usb_transport.py`）。
  → Swift 重写时 DUML 部分用 libusb(hidapi) 即可，帧格式与 Windows 完全相同。
- DUML 帧格式（`g3tool.py:36-100`）：
  - 头 `0x55`，长度 `len = len(body)+6`（bit8-9 放在 byte2 的低 2 位，并或 `0x04`），CRC8 覆盖前 3 字节；
  - body 布局 `[HOST=0x2A, dst, seq_lo, seq_hi, ack, cmd_set, cmd_id, payload...]`；
  - CRC8 表多项式 `0x8C`、初值 `0x77`；CRC16 多项式 `0x8408`、初值 `0x3692`（低字节在前）。
  - 握手 = 4 个初始化包（间隔 50 ms）+ 24 个轮询包（间隔 60 ms），然后 3 秒内读 `</dji>`。
  - **开 ADB 的包** = `make_pkt(dst=0x1B(WMS), cmd_set=0x07, cmd_id=0x64, payload=[0x01], ack=0x40, seq=0x2711)`，
    发出后眼镜会重新枚举（`g3tool.py:99-100`）。
- ADB 通道：优先用自带 `adb devices`；如果 visor 运行时占着 USB（ADB 掉线但 USB 在），
  用设备端的 `visor-device-access` 抢回：
  `/blackbox/system/visor/libexec/visor-device-access {persistent|temporary|boot|status|disable}`
  （`g3core.acquire_adb()`，字符串可见它会写 `/blackbox/system/visor/etc/adb.conf` 的
  `persistent=%d`、把 `sys.usb.config` 设为含 `adb` 的组合、用 `/dev/.visor_adb_authorized` 做标记）。
- 常见失败原因（原代码写死的用户提示，`g3ops.py:228-232`）：
  ① DJI Assistant 2 正开着占用接口（要连托盘一起完全退出）；
  ② 数据线只供电；③ 眼镜没开机/正在重启/升级。

### 1.2 固件与构建

- 唯一允许 `ro.build.version.incremental == 38460`：
  - Mac 侧 `g3ops.install()` 第 3 步校验，不等则 `ToolError("固件 X ≠ 38460；请先刷 01.00.1600")`（`g3ops.py:333-336`）；
  - 设备侧 `device_install.sh` 再次校验，不等则 `ABORT: build X is not 38460` + `RESULT: FAILED` + `exit 2`。
- `device_install.sh` 里还有一层：`etc/boot-permissive-pa` 的 `allow:` 列表写着
  `29020,35808,38460`（三个允许的 build id），`libvisor-boot-prep.so` 在开机时会读它，
  不匹配就报 `shim: no allowed boot-state candidate`，启动注入被放弃。
- 插件元数据也锁固件：`plugin.json` 的 `targets.firmware = ["38460"]`，
  `runtime-38460.admit` 内容就是 `38460`（运行时准入检查）。

### 1.3 SELinux（**必须先 permissive**）

- 设备出厂是 enforcing。enforcing 下 `/data/local/tmp` 写不进去（`adb push` 看起来成功其实失败），
  `/vendor` 无法 remount rw，`/proc/sysrq-trigger` 也会被拒（`g3core.py:205-212,275-279`）。
- 切换手段按顺序尝试（`g3core.set_selinux()`，`g3core.py:248-272`）：
  ```
  setenforce 0
  echo 0 > /sys/fs/selinux/enforce
  busybox devmem 0x17b6649 8 0x00
  busybox chmod 0777 /data/local/tmp
  ```
  注意：它的**判定不是读 `getenforce`**，而是「`/data/local/tmp` 能不能真写进去」（`tmp_writable()` 探针：
  `mkdir -p /data/local/tmp/g3ai && touch .probe && rm`，见到 `PROBE_OK` 才算成功）。
- 工作原理：内核 `selinux_enforcing` 是一个 32 位字，位置 `0x17B6648`，值
  `0x01000100` = enforcing / `0x01000000` = permissive；代码只改低字节 `0x17B6649`
  （`g3core.py:29-30`；G3Reset 里是 `SELINUX_WORD/SELINUX_BYTE`，`G3Reset/core.py:348-352`）。
  `etc/boot-permissive-pa` 的 `scan:0x17B0000:65536` 就是「在这个 64 KiB 窗口里扫描该字」的配置，
  说明这个地址是 build 相关的，**换固件就会写错内核内存**。
- 恢复 enforcing：`busybox devmem 0x17b6649 8 0x01` +（G3Reset 还会再核对该字是否回到 `0x01000100`）。
- **安装完成后设备会长期处于 permissive**：`/vendor` 注入的 `libvisor-boot-prep-*.so`
  (`visor_boot_prepare_v1`) 每次开机按 `boot-permissive-pa` 再切一次 permissive。
  只有撤掉 `/vendor` 钩子（恢复原厂）后才会回到 enforcing。这是安全上必须写进产品文档的事实。

### 1.4 电量

- `g3ops.install()`：读电量（`dumpsys battery | grep -m1 'level:'`，兜底
  `cat /sys/class/power_supply/*/capacity | head -1`，`g3ops.py:781-788`）；
  `< 20%` 只打警告，**不中止安装**（`g3ops.py:337-341`）。
- 刷写（G3Flasher）：`< 20%` 直接拒绝（升级中心也会返回 `ret=204`）。

### 1.5 其它运行前提

- 建议只插一台眼镜（多设备时原代码只用 `devs[0]`，`G3Reset/core.py:196-208` 会打警告）。
- 主机不能有另一个 adb server 抢占（自带 `adb.exe` 会自己 start-server）。
- `/data` 需要 ≥ payload 总量（约 10.5 MiB）+ ipk 解包后的运行时（约 12 MiB），原安装器**没有**
  显式空间检查（G3Flasher 有；这是安装器的空缺）。
- 宿主 `~` 下不要有同名 adb 端口冲突；重启后 adb 可能短暂消失（等待逻辑见 §2.3/§2.8）。

---

## 2. 安装流程（Mac 侧命令级伪代码）

入口：`DeviceOps.install(ctx, params)`，`params` 里只用到 `frequency_mhz`（可选）。
共 **9 步**，步骤标签写死在 `g3ops.py:318-323`：

```
[1/9] 检测眼镜（USB / DUML）
[2/9] 取得 ADB
[3/9] 预检固件 / 备份原厂
[4/9] 推送运行时负载
[5/9] 安装运行时 + /vendor 钩子
[6/9] 重启眼镜
[7/9] 等待开机 / 重新取得 ADB
[8/9] 安装后验证
[9/9] 切到 Analog
```

### 2.0 总体伪代码（Swift 可直接照抄控制流）

```swift
// 所有字符串都是 adb shell 里的设备端命令；serial 来自 adb devices
func install(freqMHz: Int?) throws {
  // 1) 检测：DUML 握手（拿 device/firmware/台数），失败则退回 ADB-only
  let info = try detectSafe()                     // 失败条件：既无 DUML 也无 adb devices

  // 2) 取 ADB
  let serial = try ensureADB()                    // 见 2.2

  // 3) 固件门 + 备份
  let inc = try shell("getprop ro.build.version.incremental", serial, timeout: 90)
  guard inc == "38460" else { throw ToolError("固件 \(inc) ≠ 38460") }
  _ = battery(serial)                             // 只警告
  _ = try shell("mkdir -p /data/local/tmp/g3ai", serial, timeout: 90)
  _ = try shell("cp -f /vendor/default.prop /data/local/tmp/g3ai/default.prop.stock 2>/dev/null; " +
                "mkdir -p /data/local/tmp/g3ai", serial, timeout: 90)

  // 3b) SELinux 就绪探针
  var writable = try tmpWritable(serial)          // mkdir/touch/rm 探针
  if !writable {                                   // enforcing（或读到的模式不可靠）
    _ = try setSELinux(permissive: true, serial)   // 见 1.3
    writable = try tmpWritable(serial)
  }
  guard writable else { throw ToolError("临时目录写不进去（SELinux 拦住）") }

  // 4) 推送 15 个 payload 文件（见 2.5 的表，逐文件 size 校验 + 3 次重试）
  try pushPayload(serial)

  // 5) 设备端安装（脚本自己把日志写到 install.log；Mac 只看 tail -40）
  do {
    let out = try shell("sh /data/local/tmp/g3ai/device_install.sh; " +
                        "tail -40 /data/local/tmp/g3ai/install.log",
                        serial, timeout: 900)
    guard out.contains("RESULT: OK") else { throw ToolError("脚本没有返回 RESULT: OK") }
  } finally {
    _ = try? setSELinux(permissive: false, serial) // 恢复 enforcing（失败也不阻塞）
  }

  // 6) 重启
  try rebootViaSysrq(serial)                       // 先 set_selinux(true) 再 sysrq
  sleep(4)

  // 7) 等回连（150 s），再持久授权 + 重新取序列号
  var s2 = try waitBack(150)
  _ = try? acquireADB(persistent: true)
  s2 = try refreshSerial()                         // 重启后 serial 可能变

  // 8) 验证：tail 三个日志 + 读 analog 状态
  for f in ["boot-shim.log","gui-boot.log","preload-shim.log"] {
    _ = try shell("tail -6 /blackbox/system/visor/var/log/\(f) 2>&1", s2)
  }
  _ = try readAnalog(s2)

  // 9) 切到 Analog
  _ = try selectAnalog(s2, freqMHz)                // 返回是否确认 active
}
```

### 2.1 第 1 步：检测设备（DUML 优先，ADB 兜底）

`_detect_safe()`（`g3ops.py:166-185`）：

1. `core.detect(unit_index)` → `list_units()` + DUML 握手，得到 `device/firmware/packet/count`；
   握手拿不到 firmware 时 `g3core.detect()` 会退一步用 `adb shell getprop ro.build.version.incremental` 补。
2. 若 DUML 抛异常（装过 visor 的机器 bulk 模块可能占住 DUSS 通道），打印
   `DUML 通道不可用（…），改用 ADB 通道`，再试 `adb devices`；有设备就返回
   `{"device": serial, "firmware": None, "packet": None, "count": 0, "adb_only": True}`。
3. 两条都不行 → 整个 install 失败。

判定：**DUML 失败不算失败**，只要 ADB 有设备就继续（失败提示里会建议关 DJI Assistant）。

### 2.2 第 2 步：取得 ADB（`_ensure_adb`，`g3ops.py:187-232`）

```
for i in 0..<10:                       # 先耐心等 ~15 s（刚重启时 adb 会短暂消失）
    if adb_devices(): return devs[0]
    sleep 1.5
# 15 s 还没有 → 发 DUML 使能
try enable_adb(unit_index)             # DUML 握手 + cmd 0x64 包；失败只记日志
serial = wait_adb(20)                  # 20 s 轮询 adb devices（0.2 s 一次）
if serial: return serial
# 普通使能没起来 → 抢 visor 窗口授权
try return acquire_adb(unit_index, persistent=true)
# acquire_adb: 最多 6 轮 { enable_adb; 12 s 内每 0.15 s 查 adb; 一旦出现就执行
#              visor-device-access persistent; sleep 2; 再查一次; 成功返回 }
# 再等 30 s（眼镜可能正在重启）
for 20: sleep 1.5; if adb_devices(): return devs[0]
raise ToolError("没能打开眼镜的调试通道。① DJI Assistant… ② 数据线… ③ 没开机…")
```

时间预算：15 s（首轮）→ DUML → 20 s（wait_adb）→ acquire 最长约 6×(12+1)+2 ≈ 80 s → 30 s（末轮），
总计最坏约 2.5 分钟。

### 2.3 第 3 步：固件预检 + 备份 + SELinux 探针（`g3ops.py:332-372`）

| # | 设备端命令 | 超时 | 失败判定/处理 |
|---|---|---|---|
| 3.1 | `getprop ro.build.version.incremental` | 90 s（`core.shell` 默认） | `!= "38460"` → 立即 `ToolError`（提示先刷 01.00.1600） |
| 3.2 | `dumpsys battery 2>/dev/null \| grep -m1 'level:'`；兜底 `cat /sys/class/power_supply/*/capacity 2>/dev/null \| head -1` | 20 s | 读不到不报错；`<20%` 只警告 |
| 3.3 | `mkdir -p /data/local/tmp/g3ai` | 90 s | 失败不致命（后面推送会再 mkdir） |
| 3.4 | `cp -f /vendor/default.prop /data/local/tmp/g3ai/default.prop.stock 2>/dev/null; mkdir -p /data/local/tmp/g3ai` | 90 s | 不致命；这一步备份的**才是真·原厂 default.prop**，G3Reset 会优先用它 |
| 3.5 | `getenforce 2>&1 \|\| cat /sys/fs/selinux/enforce 2>&1` | 90 s | 只记日志（结果不可靠，enforcing 下可能被拒） |
| 3.6 | 探针 `(mkdir -p /data/local/tmp/g3ai && touch /data/local/tmp/g3ai/.probe && rm -f /data/local/tmp/g3ai/.probe) >/dev/null 2>&1 && echo PROBE_OK` | 90 s | 无 `PROBE_OK` → 依次尝试 `setenforce 0` / `echo 0 >/sys/fs/selinux/enforce` / `busybox devmem 0x17b6649 8 0x00` / `busybox chmod 0777 /data/local/tmp`，每次后重探；仍失败 → `ToolError`（提示数据线/重启眼镜） |

> 注意 3.4 的备份必须发生在写 `/vendor` 之前；如果设备上已有 visor（default.prop 已是 252 B 修改版），
> 备份文件哈希不会等于原厂哈希，G3Reset 会拒绝使用它并改推内置原厂文件（见 §6.4）。

### 2.4 第 4 步：推送 payload（`_push_payload` + `_push_checked`，`g3ops.py:441-494`）

先建远端骨架：

```
mkdir -p /data/local/tmp/g3ai/ipk /data/local/tmp/g3ai/originals /data/local/tmp/g3ai/vendor/lib64
```

然后逐个推送。落盘策略（`_push_checked`）：**最多 3 次尝试**，每次先 `mkdir -p <父目录>`（60 s），
`adb push`，再用 `test -f <remote> && wc -c < <remote>` 比对本地文件大小（本地大小为 0 时跳过比对）；
三次都失败 → `ToolError("推送文件失败:… 设备返回:…")`，每次间隔 1.5 s。

| 顺序 | 本地文件（`payload/` 下） | 远端路径 | push 超时 |
|---|---|---|---|
| 1 | `opkg` | `/data/local/tmp/g3ai/opkg` | 180 s |
| 2 | `opkg.conf` | `/data/local/tmp/g3ai/opkg.conf` | 180 s |
| 3-8 | `ipk/*.ipk`（**字典序**：analog-video, bulk, core, goggles-ui, log-tcp, standard） | `/data/local/tmp/g3ai/ipk/<name>` | 600 s/个 |
| 9-10 | `originals/dji_glasses`、`originals/dji_upgrade`（字典序） | `/data/local/tmp/g3ai/originals/` | 300 s |
| 11 | `vendor/default.prop`（**修改版，252 B，含 `ro.boot.json`**） | `/data/local/tmp/g3ai/vendor/default.prop` | 300 s |
| 12-15 | `vendor/lib64/*`（4 个，字典序） | `/data/local/tmp/g3ai/vendor/lib64/` | 300 s |
| 16 | `scripts/device_install.sh`（不在 payload 里，单独推） | `/data/local/tmp/g3ai/device_install.sh` | 300 s |

收尾：

```
chmod 755 /data/local/tmp/g3ai/device_install.sh /data/local/tmp/g3ai/opkg
ls -l /data/local/tmp/g3ai/device_install.sh 2>&1     # 输出为空或含 "No such file" → ToolError
```

判定：脚本文件没落地就中止（`g3ops.py:490-493`）；其它文件靠 size 校验。

### 2.5 第 5 步：执行设备端安装（`g3ops.py:378-393`）

```
sh /data/local/tmp/g3ai/device_install.sh; tail -40 /data/local/tmp/g3ai/install.log
```

- 超时 **900 s**（`core.shell(..., timeout=900)`）。
- 脚本用 `exec >> install.log 2>&1` 把自身输出全写进日志，所以 Mac 侧看到的输出 = 最后 40 行日志。
- 判定：输出里必须含字符串 **`RESULT: OK`**；否则 `ToolError("设备端安装脚本没有返回 RESULT: OK，日志见上")`。
- `finally` 里无论成败都 `set_selinux(False)` 恢复 enforcing（失败只记日志）。
  （紧接着第 6 步重启时又会临时切回 permissive。）

### 2.6 第 6 步：重启（`g3ops.py:395-399`；`g3core.reboot`）

```
set_selinux(permissive: true)              # 读探针；不写的话 sysrq 被拒
sync; echo b > /proc/sysrq-trigger         # 硬重启，不是 reboot 命令
```

- 设备端命令超时 10 s；然后 Mac 侧 `sleep 4`。
- **风险**：`echo b` 是 sysrq 立即重启，不是优雅关机；虽先 `sync`，但仍在写盘时重启有损 `/data` 的风险。

### 2.7 第 7 步：等待开机 / 重新取得 ADB（`_wait_back`，`g3ops.py:234-255,401-420`）

```
deadline = now + 150 s
while now < deadline:
    if adb_devices(): return devs[0]
    if list_units() && now - last_acquire > 15:
        last_acquire = now
        try return acquire_adb(persistent: true)     # USB 回来了但 ADB 被 visor 占住
    sleep 2
raise ToolError("等了 150 秒眼镜还没回来…")
```

回连后再 `acquire_adb(persistent: true)`（失败不影响继续），然后**最多 20 次、每次 3 s** 重新取
`adb devices[0]` 作为后续序列号（重启后 serial 可能变，`g3ops.py:409-419`）。

### 2.8 第 8 步：安装后验证（`g3ops.py:422-428`）

逐行 tail 三个日志（各 `tail -6`）：

```
tail -6 /blackbox/system/visor/var/log/boot-shim.log
tail -6 /blackbox/system/visor/var/log/gui-boot.log
tail -6 /blackbox/system/visor/var/log/preload-shim.log
```

然后 `_read_analog()`（§5.4）并打印 `analog-video.status`。
**注意：这一步不抛错**——只记录日志，真正的判定在第 9 步和 `verify` 任务。

### 2.9 第 9 步：切到 Analog（`_select`/`_select_inner`，`g3ops.py:496-536`）

设备端脚本由 Mac 生成（避免 adb shell 引号地狱），路径 `$TMPDIR/g3_select_analog.sh`：

```sh
#!/system/bin/sh
[若有频点] /blackbox/system/visor/bin/pluginloaderctl invoke \
              analog-video.configuration.set '{"frequency_mhz":5470..5945}'
/blackbox/system/visor/bin/pluginloaderctl invoke analog-video.source.set '{"selected":true}'
```

执行序列：

| # | 命令 | 超时 | 说明 |
|---|---|---|---|
| a | `adb push` 本地脚本 → `/data/local/tmp/select_analog.sh` | 120 s | 不校验 size |
| b | `chmod 755 /data/local/tmp/select_analog.sh` | 60 s | |
| c | `sh /data/local/tmp/select_analog.sh 2>&1 \| head -5` | 60 s | 把 ctl 返回打印出来 |
| d | 轮询：每 3 s 读一次 `_read_analog()`，总预算 24 s | — | 若 `phase=="active"` 或 `active==true` → 成功 |
| e | 若未 active 且重试 <2 次且剩余 <16 s → 静默重跑一次脚本（最多 2 次额外重发） | 60 s | 眼镜在菜单/待机时第一次可能不生效 |

失败（24 s 没确认）只返回 `False`，由调用方打印
`已发出切换请求，但状态还没到 active；可在眼镜上打开一次机型菜单再试`，**不中止安装**。
`_select()` 还会兜住所有异常（返回 False），保证「安装完成了但自动切换没成」不影响整体结果。

### 2.10 安装流程的失败矩阵

| 步骤 | 失败表现 | 设备状态 | 恢复动作 |
|---|---|---|---|
| 固件 ≠ 38460 | Mac 侧直接报错（设备侧脚本也有同样的门） | 未做任何修改 | 先刷 01.00.1600 |
| ADB 拿不到 | `ToolError`：三条常见原因 | 未修改 | 关 DJI Assistant / 换线 / 等开机 |
| 临时目录不可写 | `ToolError`：SELinux 拦住 | 未修改 | 重启眼镜再试；检查是否已 permissive |
| 推送落地失败 | `ToolError`，含设备返回 | 部分文件已在 `/data/local/tmp/g3ai`，可重跑 | 直接重试（脚本幂等、只补缺失） |
| `device_install.sh` 失败 | 日志尾部有 `RESULT: FAILED` / `ABORT:` / `VERIFY FAIL` | 半装：opkg 可能已装一部分、`/vendor` 可能已 remount rw 但文件没写全 | ①先看 `install.log`；②`/blackbox` 不一致时手工跑 `sh device_install.sh restore`；③G3Reset 兜底 |
| 重启后没回来 | `等待 150 秒…` | 眼镜可能卡开机（`/vendor/default.prop` 已注入但 JSON/库缺失） | 用 `rollback_visor_hooks.sh`（§7.3）或 G3Reset |
| 验证读不到插件 | 日志提示 | 运行时没跑起来 | 重跑安装（install 模式）或 `visor_manual_start.sh` |
| 切换未确认 | 安装仍算成功 | 插件在、未 selected | 手动点「开启模拟图传」/ 在眼镜菜单里再触发一次 |

### 2.11 Swift 重写要点（从这份 Python 实现里必须保留/必须换掉的东西）

**必须保留的语义**

1. 固件门（Mac + 设备端各一次）、SELinux 探针（用「能否写 tmp」而不是 `getenforce`）、
   推送后逐文件 size 校验、`RESULT: OK` 判定、重启后重新取 serial、切换的 24 s 轮询与最多 2 次重发。
2. **设备端脚本保持二进制一致**：`device_install.sh` 是唯一权威安装逻辑，Swift 侧不要用 Swift 重写它，
   而是把同一份脚本作为资源打包、推送、`sh` 执行（并校验 sha256，见 §8.2）。
3. 「写本地 .sh 再 push 执行」的模式：所有带 JSON/引号的命令都放进 `.sh` 里，
   避免 `adb shell` 的多层转义。
4. 关键路径不要「顺手清理」：`/data/local/tmp/g3ai/default.prop.stock` 必须保留（G3Reset 依赖），
   `/data/local/tmp/g3reset/removed-*` 是回滚留底。

**必须换掉的**

| Python 实现 | 原因 | Swift 做法 |
|---|---|---|
| `core.ADB = .../tools/platform-tools/adb.exe` | Windows 独占 | 打包 Darwin `platform-tools/adb`，或 `PATH` 查找；参数行为一致（`adb -s <serial> shell <cmd>`、`adb push`） |
| `g3tool.dji_backend()` 校验 `libusb0_device.dll` 哈希 | Windows 驱动方案 | macOS 用 libusb-1.0 backend，claim IF4 即可；DUML 帧逐字节照抄（`g3tool.frame/make_pkt/handshake_packets/enable_packet`） |
| `subprocess.CREATE_NO_WINDOW`、`PYTHONIOENCODING` | Windows/CPython 专属 | 去掉 |
| 打包版不能起子进程 → 进程内 `importlib` 载入 G3Reset | PyInstaller 限制 | Swift 直接实现 reset 步骤（§6），不依赖 Python |
| `g3ops.python()` 找系统 python | 同上 | 不需要 |

**建议的 Swift 分层**（对应本规格的章节）

- `DumlTransport`（§1.1）：libusb 枚举/claim/读写 + 帧编解码 + 握手 + `enable_adb`。
- `AdbClient`（§1.1/§2）：`devices/ shell -s / push / pull`，所有调用带显式 timeout，
  stdout+stderr 合并（原实现 `adb()` 就是 `stdout+stderr` 拼接）。
- `PayloadPusher`（§2.4/§8）：资源清单 + size/sha256 校验。
- `DeviceInstaller`（§2）：9 步状态机 + 失败矩阵。
- `RuntimeControl`（§5）：`pluginloaderctl invoke` 封装 + JSON 解析。
- `StockRestorer`（§6）：survey/reset/verify 三段式。

---

## 3. 设备端 `device_install.sh` 做了什么（逐步）

文件：`scripts/device_install.sh`（7,148 B，sha256 见 §8.2）。
运行契约：

```
用法: sh device_install.sh [install|restore]     # 默认 install
运行目录: /data/local/tmp/g3ai （PKG）
常量:     R=/blackbox/system/visor
日志:     /data/local/tmp/g3ai/install.log （每次运行先清空，然后 exec >> 它）
退出码:   0 正常；2 固件不符；其它由最后 RESULT 行决定
```

### 3.1 逐步

**Step 0 — 固件门**
```sh
FP=$(getprop ro.build.version.incremental)
[ "$FP" = "38460" ] || { echo "ABORT: build $FP is not 38460"; echo "RESULT: FAILED"; exit 2; }
```

**Step 1 — 停运行时（避免文件被占用 / 服务自动重启）**
```sh
pkill -9 pluginloaderd
pkill -9 pluginloader-bulk
pkill -9 pluginloader-log-tcp
sleep 1
```

**Step 2 — （仅 `restore` 模式）清空运行时树**
```sh
for i in 1 2 3; do
  umount "$R/run"; umount -l "$R/run"
  [ -d "$R/run" ] || break
  rm -rf "$R/run" || break
  sleep 1
done
rm -rf "$R"
```
原因：`/blackbox/system/visor/run` 可能是 tmpfs/bind 挂载点，直接 `rm -rf` 会失败或残留。

**Step 3 — 建目录骨架（opkg 装第一个包之前就必须存在）**
```
/blackbox/system/visor/
  bin  sbin  libexec  lib  etc  etc/keys  share  include
  run
  var/log   var/state/enabled   var/recovery
  var/opkg/{info,lists,cache,tmp}          ← tmp 尤其重要，缺了 opkg 直接失败
  var/install/{inbox,processing,archive,quarantine,receipts}
  var/security  var/originals
```
权限：
```sh
chmod 0755 $R $R/bin $R/sbin $R/libexec $R/lib $R/etc
chmod 0700 $R/etc/keys $R/var/install $R/var/install/inbox $R/var/install/processing \
           $R/var/install/archive $R/var/install/quarantine $R/run
```
日志 `skeleton ready`。

**Step 4 — 用 opkg 装 5 个包（顺序固定，core 必须最先）**
```sh
OPKG=/data/local/tmp/g3ai/opkg; CONF=/data/local/tmp/g3ai/opkg.conf; chmod 755 $OPKG

# 1) core
$OPKG -f $CONF install --force-reinstall --force-overwrite $PKG/ipk/pluginloader-core_0.3.239_aarch64.ipk
# 2) standard 组（一条命令 4 个包，顺序即参数顺序）
$OPKG -f $CONF install --force-reinstall --force-overwrite \
    pluginloader-bulk_0.2.22_aarch64.ipk \
    pluginloader-goggles-ui_0.3.192_aarch64.ipk \
    pluginloader-log-tcp_0.1.11_aarch64.ipk \
    pluginloader-standard_0.3.239_aarch64.ipk
# 3) analog-video（最后）
$OPKG -f $CONF install --force-reinstall --force-overwrite pluginloader-analog-video_0.3.119_aarch64.ipk
```
脚本对每个 `$?` 只 `echo "core rc=$?"` 等，**不检查 rc**；最终成败靠文件校验。
为什么必须走 opkg（脚本注释原文）：直接拷文件树会让 visor 的安装记录
（`var/opkg/status`、`var/install/receipts`）不一致，开机会卡在 `gui-worker runtime-prepare`。

**Step 5 — 还原 originals（ipk 不提供的两个文件）**
```sh
mkdir -p $R/var/originals
cp -a $PKG/originals/dji_glasses $PKG/originals/dji_upgrade $R/var/originals/
```
`dji_glasses`(338,096 B) / `dji_upgrade`(72,272 B) 是 `/system/bin/` 两个原厂二进制的洁净副本，
`pluginloader-service-wrapper` / `libpluginloader-shim.so` 在需要回到原厂服务时会
从 `/blackbox/system/visor/var/originals/<name>` 取回（`libpluginloader-shim.so` 字符串可见）。

**Step 6 — 写 boot 配置（ipk 不提供，缺了开机会报错）**
```sh
printf 'gui-v1\n'                                   > $R/etc/boot-entry
printf 'scan:0x17B0000:65536\nallow:29020,35808,38460\n' > $R/etc/boot-permissive-pa
chmod 600 $R/etc/boot-entry $R/etc/boot-permissive-pa
```
- `boot-entry`：boot 布局选择（`gui-v1` = 接管 GUI；`visor-removal`/`GUI_LAYOUT` 逻辑也读它）。
- `boot-permissive-pa`：`libvisor-boot-prep.so` 的 SELinux permissive 配置——
  `scan:<起始地址>:<长度>` 决定在哪个 64 KiB 窗口里扫描 `selinux_enforcing` 字，
  `allow:<build id 列表>` 决定哪些固件允许注入；不匹配时日志是
  `shim: no allowed boot-state candidate`。

**Step 7 — 启用标记（mode 000）+ 预载计划**
```sh
mkdir -p $R/var/state/enabled
for p in goggles-ui analog-video bulk log-tcp; do : > "$R/var/state/enabled/$p"; done
chmod 000 $R/var/state/enabled/{goggles-ui,analog-video,bulk,log-tcp}

mkdir -p $R/run/preload
printf '%s\n%s\n' \
  "$R/lib/core/components/goggles-ui/libgoggles_ui.so" \
  "$R/lib/plugins/analog-video/libanalog_video.so" > $R/run/preload/dji-glasses.list
printf 'bulk\nlog-tcp\n' > $R/run/preload/modules.list
chmod 600 $R/run/preload/dji-glasses.list $R/run/preload/modules.list
```
- **标记文件是空文件 + `chmod 000`**。这是本安装器里最反直觉、最容易写错的一步。
  逆向 `libpluginloader-shim.so` 的 `visor_preload_early_ui()`（objdump 0x264c–0x26ac）确认判据是：
  `lstat("/blackbox/system/visor/var/state/enabled/goggles-ui")` 成功 **且**
  `S_ISREG(st_mode)` **且** `st_uid == 0` **且** `(st_mode & 0o22) == 0`（组/其他不可写），
  通过后才 `setenv("PLUGINLOADER_EARLY_GUI","1")` 并 `dlopen(libpluginloader.so)`。
  即：**root 拥有的普通文件、不要有 g/o 写位**；安装器用 `chmod 000` 满足它且隐藏内容。
  写成目录、symlink、非 root 所有，或 0644/0664，都会让早期注入不生效。
- `run/preload/*.list`：GUI 进程的 preload 计划与模块计划（每行一个绝对路径/模块名），
  内容是「先 goggles-ui 后 analog-video」（顺序敏感）。`/run` 若是 tmpfs，重启后由
  `pluginloader-lifecycle prepare-boot` 重建等价内容。

**Step 8 — 写 `/vendor` 五个注入文件（整个安装最关键、最危险的一步）**
```sh
B=/data/local/tmp/g3ai/default.prop.stock
[ -f /vendor/default.prop ] && cp -f /vendor/default.prop "$B"     # 再次确保原厂备份
mount -o remount,rw /vendor; echo "remount rw rc=$?"

put() {                                   # 原子替换
  SRC_F=$1; DST=$2; TMP="$DST.g3new"
  cat "$SRC_F" > "$TMP" || { echo "FAIL write $DST"; return 1; }
  chmod 644 "$TMP"; chown root:root "$TMP"
  chcon u:object_r:vendor_file:s0 "$TMP" 2>/dev/null
  sync
  mv -f "$TMP" "$DST" || { echo "FAIL rename $DST"; return 1; }
  echo "wrote $DST"
}
```
写入清单（**default.prop 必须最后**，因为它一写就决定下次开机是否加载 visor）：

| # | 来源（staging） | 目标（/vendor） |
|---|---|---|
| 1 | `vendor/lib64/libvisor-boot-prep-a7aee21c….so` | `/vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so` |
| 2 | `vendor/lib64/libvisor-gui-boot-1c163e69….so` | `/vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so` |
| 3 | `vendor/lib64/visor-gui.json` | `/vendor/lib64/visor-gui.json` |
| 4 | `vendor/lib64/visor-default.prop.stock` | `/vendor/lib64/visor-default.prop.stock` |
| 5 | `vendor/default.prop`（252 B 修改版） | `/vendor/default.prop` |

然后逐文件 sha256 校验（硬编码在脚本里）：
```sh
verify acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41 /vendor/default.prop
verify 4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015 /vendor/lib64/visor-default.prop.stock
verify a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff /vendor/lib64/libvisor-boot-prep-….so
verify 1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739 /vendor/lib64/libvisor-gui-boot-….so
verify a5176ce913149a5a627894f32eb5d44b5217e10fa2b8a7ea827d9de44b71c0f6 /vendor/lib64/visor-gui.json
grep -q 'ro.boot.json=/vendor/lib64/visor-gui.json' /vendor/default.prop
```
最后 `sync` + `mount -o remount,ro /vendor`，打印 inventory，成功则输出 `RESULT: OK`。

### 3.2 注入原理（为什么是这 5 个文件）

- `/vendor/default.prop` = 原厂 210 B 内容 + 一行 **`ro.boot.json=/vendor/lib64/visor-gui.json`**
  （diff 已验证：唯一差异就是这一行）。DJI 的 GUI 加载器读 `ro.boot.json` 指向的 JSON。
- `visor-gui.json`（218,238 B）= DJI 原厂 `/system/etc/dji.json` 的副本（`visor-gui-files` 以它为底稿生成），
  唯一关键改动在 `process.dji_glasses.self_lib`：
  ```json
  "self_lib":[{"name":"/vendor/lib64/libvisor-gui-boot-1c163e69….so"}]
  ```
  即：让原厂 `dji_glasses` 进程在启动时加载 visor 的 gui-boot 钩子。
- `libvisor-gui-boot-<sha>.so`（31,176 B）：导出 `visor_gui_manager_prepare`，有 `.init_array`；
  负责在 GUI 进程里做早期注入（`/vendor/lib64/libpluginloader-shim.so`、
  `PLUGINLOADER_EARLY_GUI`、绑 `libpluginloader.so`、写 `boot-shim.log` 等）。
- `libvisor-boot-prep-<sha>.so`（2,272,080 B）：导出 `visor_boot_prepare_v1`，读
  `etc/boot-permissive-pa` 切 permissive、写 `boot-shim.log`；由固件在启动早期按约定 dlsym 调用。
  （`visor-gui-files`/`visor-boot-state-scan` 里可见 `visor_boot_prepare_v1` 相关路径与
  `/vendor/lib64/libvisor-boot-prep-%s.so` 命名模式；具体调用点不在本包内——**推断**。）
- `visor-default.prop.stock`（210 B）：原厂 default.prop 的参考副本（`visor-gui-files` 用来判断
  `ro.boot.json` 是否需要回滚）。
- 文件名里的长哈希 = **文件内容 sha256**（已验证 `shasum` 与文件名一致），固件按该命名加载。

### 3.3 幂等性与两种模式

| 模式 | 行为 | 何时用 |
|---|---|---|
| `install`（默认） | 不删任何东西：建缺失目录、opkg `--force-reinstall`、重写 boot 配置/标记/计划、重写 5 个 `/vendor` 文件 | 正常安装；补装；修半装（只要 `/blackbox` 基本完整） |
| `restore` | 先卸 `/run`、`rm -rf /blackbox/system/visor`，再从 ipk 全量重装 | `/blackbox` 记录不一致 / 卡 `runtime-prepare` / 需要「设备端重装运行时」时 |

> Analog RX 的 `install()` **只调用默认的 install 模式**；`restore` 模式没有任何自动入口
> （`g3ops.py:381-383` 不传参数）。Swift 版建议把 `restore` 做成显式的「设备端修复」操作。

### 3.4 未被 g3ops 使用的旧脚本（保留但别误用）

| 脚本 | 用途 | 与正式流程的差异 |
|---|---|---|
| `install_visor_hooks_noreboot.sh` | 只写 5 个 `/vendor` 钩子，不重启 | staging 目录是 `/data/local/tmp/maxg3-hooks`（不是 `g3ai`），tmp 文件名后缀 `.visor.new`；步骤 8 的早期版本 |
| `restore_runtime.sh` | 只重建 `/blackbox/system/visor` | staging 是 `/data/local/tmp/visor-offline`，且 originals 拷贝顺序有 bug（先 `cp` 后 `mkdir -p`） |
| `rollback_visor_hooks.sh` | 紧急回滚 `/vendor` | 从 `/data/local/tmp/default.prop.stock` 恢复（**注意不是 `g3ai/default.prop.stock`**），用 `busybox devmem` 先切 permissive，最后再切回 enforcing |
| `visor_manual_start.sh` | 开机没接管 GUI 时手工拉起 visor | 重写 preload 计划 → `pluginloader-lifecycle reconcile/prepare-boot` → `shim-manager mount` → 起 `pluginloaderd` → `service-manager restart dji-glasses` |

---

## 4. ipk 包清单与落盘路径

### 4.1 包格式

6 个 ipk 全部是 **ar(1) Debian 二进制包 v2.0**：

```
debian-binary       内容 "2.0\n" (4 B)
control.tar.gz      控制脚本 + 元数据
data.tar.gz         文件树（绝对路径以 / 开头）
```
`payload/opkg.conf`（461 B）指定安装根与数据库位置：

```
dest root /
arch aarch64 100
option status_file /blackbox/system/visor/var/opkg/status
option info_dir    /blackbox/system/visor/var/opkg/info
option lists_dir   /blackbox/system/visor/var/opkg/lists
option cache_dir   /blackbox/system/visor/var/opkg/cache
option tmp_dir     /blackbox/system/visor/var/opkg/tmp
option lock_file   /blackbox/system/visor/run/opkg.lock
option check_signature 0
option check_pkg_signature 0
option force_downgrade 1
option force_overwrite 1
```
→ data.tar 里的 `/blackbox/system/visor/...` 会被**原样**装到设备根。

### 4.2 清单

| ipk | 版本 | ipk 大小 | sha256（payload 文件） | 安装后 | 文件数 | 依赖 | 关键 conffiles |
|---|---|---|---|---|---|---|---|
| `pluginloader-core_0.3.239_aarch64.ipk` | 0.3.239 | 2,575,844 | `17fbf6a7…b01de` | ≈3,968 KiB | 90 | — | `etc/opkg.conf`, `etc/security.conf`, `etc/keys/*.pub` |
| `pluginloader-standard_0.3.239_aarch64.ipk` | 0.3.239 | 966 | `d1046843…052bc` | 0（元包，data 为空） | 0 | core≥0.3.239, goggles-ui≥0.3.192, bulk≥0.2.1, log-tcp≥0.1.0 | — |
| `pluginloader-goggles-ui_0.3.192_aarch64.ipk` | 0.3.192 | 975,924 | `8a8f02a5…ffeaf` | ≈1,684 KiB | 13 | core≥0.3.215 | — |
| `pluginloader-bulk_0.2.22_aarch64.ipk` | 0.2.22 | 45,852 | `4a1ec910…19d8c` | ≈288 KiB | 6 | core≥0.2.2 | `etc/bulk.conf` |
| `pluginloader-log-tcp_0.1.11_aarch64.ipk` | 0.1.11 | 6,092 | `ec2ddc2e…140f8` | ≈28 KiB | 5 | core≥0.1.0 | `etc/log-tcp.conf` |
| `pluginloader-analog-video_0.3.119_aarch64.ipk` | 0.3.119 | 4,054,194 | `9b607785…fd45a` | ≈6,568 KiB | 10 | core≥0.3.239, goggles-ui≥0.3.191 | `etc/plugins/analog-video.state`, `etc/plugins/analog-video.s2.lock` |

合计：ipk 7,658,872 B；解包后运行时约 12.5 MiB。

### 4.3 每个包装了什么、装到哪里

**core 0.3.239（90 文件）** — visor 运行时内核，全部落在 `/blackbox/system/visor/`：

| 路径 | 大小 | 作用 |
|---|---|---|
| `sbin/pluginloaderd` | 135,368 | 常驻守护进程（控制 socket、RPC、插件生命周期） |
| `bin/pluginloaderctl` | 16,896 | CLI 客户端（`invoke/rpc/status/...`，见 §5） |
| `bin/opkg` | 368,552 | 与 `payload/opkg` **完全相同**（sha `3e926122…`），装完设备上就有 opkg |
| `lib/libpluginloader.so` | 43,192 | 插件框架（被 GUI 进程 dlopen） |
| `lib/libpluginloader-shim.so` | 18,360 | LD_PRELOAD 进原厂服务进程的 shim（enabled 标记判据在这里） |
| `lib/libvisor-upgrade-guard.so` | 13,912 | 升级保护 |
| `libexec/*` | — | 31 个：lifecycle、boot、gui-boot、service-manager、module-manager、shim-manager、visor-device-access、visor-security、visor-update、visor-analog-host、visor-upgrade-guard… |
| `etc/{opkg.conf,security.conf,pc-link-install.capability}`、`etc/keys/{core,packages,authorization}.pub` | — | 配置与信任根 |
| `include/pluginloader/*.h` | — | 31 个头文件（插件 ABI 定义；Swift 侧要重写插件时是唯一文档） |
| `share/core/version` | 7 | `0.3.239` |
| `share/device-profiles/zv902/{1000,1300,35808,portable}.conf` | — | 设备规格 |
| `share/feature-contracts/zv902/*.conf` | — | 特性约束（bulk/goggles-ui/sim-display…） |
| `share/gui-boot/libvisor-boot-prep.so` | 2,272,080 | **= 写到 `/vendor/lib64/` 的同名钩子**（sha `a7aee21c…`） |
| `share/gui-boot/libvisor-gui-boot.so` | 31,176 | **= 写到 `/vendor/lib64/` 的同名钩子**（sha `1c163e69…`） |
| `share/licenses/*` | — | opkg/libarchive 许可 |

core 的 `postinst` 副作用（首次安装就会执行）：
- 建目录、`chmod 0700`（与 Step 3 相同）；
- `pluginloaderd --provision-settings`、`--provision-preferences`；
- `visor-update provision`、`visor-security status`；
- 若 `etc/boot-entry` 不存在：建符号链接
  `/blackbox/system/bootstrap/bin/boot_handoff.sh → visor-boot-handoff`，
  以及（若有 `/blackbox/system/boot.d`）`50-pluginloader.sh → pluginloader-boot`；
- 背景启动 `visor-core-restart after-package` 与 `visor-upgrade-guard after-package`。
- `prerm` 会 `visor-upgrade-guard restore`、`service-manager restore` 三个原厂服务、`killall pluginloaderd`、删掉两个符号链接。

**goggles-ui 0.3.192（13 文件）**

| 路径 | 大小 | 说明 |
|---|---|---|
| `lib/core/components/goggles-ui/libgoggles_ui.so` | 660,856 | 原厂 GUI 注入组件（preload 计划第一行） |
| `share/core/components/goggles-ui/plugin.json` / `runtime.plan` | 2,294 / 286 | 组件元数据（runtime.plan 指定 preload、service=dji-glasses、order） |
| `share/core/components/goggles-ui/external-display.vsrg` | 96,016 | 显示资源 |
| `share/core/components/goggles-ui/native-theme/*` | 49,176×5 + 2,328 + 627,763 | 原厂主题素材（图标/背景） |
| `etc/native-ui-theme.json` | 376 | 主题映射 |
| `bin/visor-pip-camera` | 47,768 | 画中画相机辅助 |

注意 `postinst` 打印 `In-goggle command UI installed disabled.`——**goggles-ui 自己不会自动启用**，
启用标记是 `device_install.sh` Step 7 手工写的（`standard` 的 postinst 也会 `lifecycle enable`，
但在 `bootstrap-defer` 场景只写标记文件）。

**bulk 0.2.22（6 文件）**：`sbin/pluginloader-bulk`、`libexec/modules.d/10-bulk.control`、
`etc/bulk.conf`、`share/core/components/bulk/{plugin.json,runtime.plan,duss-routing-overlay.json(213,823 B)}`。
postinst 还会生成 `/blackbox/system/visor/etc/bulk.token`（24 字节随机 base64，`chmod 0600`）。

**log-tcp 0.1.11（5 文件）**：`sbin/pluginloader-log-tcp`、`libexec/modules.d/20-log-tcp.start`、
`etc/log-tcp.conf`、`share/core/components/log-tcp/{plugin.json,runtime.plan}`。

**analog-video 0.3.119（10 文件）**

| 路径 | 大小 | 说明 |
|---|---|---|
| `lib/plugins/analog-video/libanalog_video.so` | 3,023,424 | **插件本体**（未 strip，带 debug_info；RPC 命令/JSON schema 都在里面） |
| `lib/plugins/analog-video/libanalog_loader.so` | 3,568,616 | loader 侧桥接（strip） |
| `share/plugins/analog-video/plugin.json` | 1,134 | 元数据：id/version/targets/commands（见 §5.2） |
| `share/plugins/analog-video/runtime.plan` | 331 | `type=preload, service=dji-glasses, library=…/libanalog_video.so, order=90, depends=goggles-ui` |
| `share/plugins/analog-video/runtime-38460.admit` | 6 | 内容 `38460`（运行时准入） |
| `share/plugins/analog-video/assets/antenna_indicator_icon.png` | 87,606 | 天线指示图标 |
| `share/plugins/analog-video/assets/{monocypher,viewer-font}-license.txt` | 9,256 / 2,426 | 许可 |
| `etc/plugins/analog-video.state` | 8,192 | 持久状态（magic `AVSTATE1` + 二进制，保存频点/band 等；conffile） |
| `etc/plugins/analog-video.s2.lock` | 0 | S2（Sparrow2）持久状态锁（conffile） |

### 4.4 安装顺序与数据库

1. core → 2. bulk/goggles-ui/log-tcp/standard → 3. analog-video。顺序由依赖决定，
   `--force-reinstall --force-overwrite` 保证重装可行。
2. opkg 状态落到 `var/opkg/status`，receipts 落到 `var/install/receipts`；
   **不要绕过 opkg 直接拷文件树**（否则 GUI 卡 `runtime-prepare`）。
3. 缓存/列表目录在 `var/opkg/{cache,lists}`；锁文件 `run/opkg.lock`。

---

## 5. 运行时控制接口（select / deselect / frequency / status）

### 5.1 控制面：`pluginloaderctl`

设备端 CLI：`/blackbox/system/visor/bin/pluginloaderctl`（16,896 B，未 strip）。
默认连接 `/blackbox/system/visor/run/control.sock`（Unix socket，可用 `--socket` 覆盖）。

```
usage: pluginloaderctl [--socket PATH] COMMAND
  status | list | probe | commands | logs [--follow]
  plugin status|enable|disable|probe ID
  package status | package install NAME.ipk
  bundle status | bundle inspect NAME.visorbundle | bundle install NAME.visorbundle [ONLINE_UNLOCK]
  security status | reconcile
  invoke FULL_COMMAND_ID [PARAMETERS_JSON] [ONLINE_UNLOCK]
  rpc REQUEST_JSON
```

请求是**一行 JSON**（写 socket）：

```json
{"v":1,"id":<n>,"method":"command.invoke","command":"<full.command.id>","params":<json>}
```

（其它 method：`hello`/`core.status`/`plugin.list`/`plugin.reconcile`/`plugin.runtime.states`/
`package.status`/`package.install`/`bundle.*`/`security.status`/`command.list`/`logs`/`log.subscribe`…，
字符串见 `pluginloaderctl` 与 `pluginloaderd`。）

响应也是一行 JSON，**成功**：

```json
{"v":1,"id":<n>,"ok":true,"result":<任意 JSON>}
```

**失败**：

```json
{"v":1,"id":<n>,"ok":false,"error":{"code":<int>,"message":"<str>"}}
```

`pluginloaderctl` 把响应行原样打到 stdout；`invoke` 的参数必须是 JSON object 或 array
（否则客户端报 `parameters must be a JSON object or array`）。
`command.list` / `commands` 能拿到每个命令的 `input_schema`、`output_schema`、`flags`、`timeout_ms`、
`online` 标记（daemon 格式串 `{"id":"%s","plugin":"%s","title":"%s",...,"input_schema":%s,...}`）。

> Swift 实现注意：这个 socket 是**设备内的 Unix domain socket**，adb 不能 `forward` 它，
> 最省事且最稳的做法仍然是 `adb shell /blackbox/system/visor/bin/pluginloaderctl invoke …`
> 然后解析 stdout 的 JSON（Analog RX 就是这么做的）。

### 5.2 已知调用与参数 schema

`analog-video` 的全部命令（`plugin.json` 的 `commands`，与二进制内 schema 一致）：

| 命令 | 参数 schema（从 libanalog_video.so 提取） | 语义 |
|---|---|---|
| `analog-video.status` | 无参数（`{"type":"object","additionalProperties":false}`） | 读完整状态，返回字段见 5.3 |
| `analog-video.configuration.set` | `{"frequency_mhz"?: int 5470–5945, "scale_percent"?: int 100–225 且 5 的倍数}`，`minProperties:1`，`additionalProperties:false` | 设置频点/缩放（下一次 session 生效；`pending_*` 字段反映待应用值） |
| `analog-video.source.set` | `{"selected": bool}`（required） | **select/deselect 主开关**；`x-visor` 元数据声明它是 `visor.source-menu.v1` 的 "Analog" 源开关，`value_field:"selected"`，输入命令 `analog-video.input.key` |
| `analog-video.source.resume` | `{"generation": "32 hex"}`（required） | 恢复上一次 session（generation 从 status 的 `display_session.generation` 取） |
| `analog-video.input.key` | `{"key": int 0–5, "generation"?: "32 hex"}`（key required） | 注入按键 |
| `analog-video.display.background` | `{"generation":"32 hex"}`（required，role=background） | 显示会话背景/前台切换 |
| `analog-video.display.foreground` | 同上（role=foreground） | |
| `analog-video.toolbar.describe` | `{"type":"object","x-visor":{"role":"descriptor"...}}` | 工具栏描述 |
| `analog-video.toolbar.model` | 无参 | 工具栏模型 |
| `analog-video.toolbar.options` | 无参 | 工具栏选项 |
| `analog-video.toolbar.event` | 见二进制（`{"order":%u}` 等） | 工具栏事件 |
| `analog-video.source.stop` | 无参 | 停止 source |
| （非 analog 插件但会用到）`goggles-ui.battery.status` | 无参 | 电量查询 |

**Analog RX 实际用到的只有 3 个**（`g3ops.py` 全文只有这些 `invoke`）：

| 调用 | 触发任务 | 参数 | 超时 |
|---|---|---|---|
| `analog-video.status` | `status()`/`verify()`/`frequency()`/`deselect()` 的存活探测、`_select_inner` 轮询 | 无 | 30–40 s |
| `analog-video.configuration.set` | `frequency(params)`、`select/install` 带频点时 | `{"frequency_mhz":<int>}` | 60 s |
| `analog-video.source.set` | `select/install`（true）、`deselect`（false） | `{"selected":true/false}` | 60 s |

**频点范围不一致（重要）**：Analog RX 的 UI 层校验 `4000 ≤ mhz ≤ 6000`
（`g3ops.frequency`，`g3ops.py:575-590`），而设备 schema 是 **5470–5945**
（`libanalog_video.so` 内嵌 schema，`minimum:5470, maximum:5945`）。
Swift 版应以设备 schema 为准并在本地先挡（4000–5469 / 5946–6000 会被设备拒绝）。

### 5.3 `analog-video.status` 的返回内容

设备侧 `status_command` 用固定格式串输出（`libanalog_video.so` 内可直接 `strings` 到）：

```json
{"stage":"native-session-port","engine_compiled":true,"core_state_known":true,
 "analog_active":<bool>,"held":<bool>,"phase":"<str>","configuration_applied":<bool>,
 "automatic_start":false,"target_qualified":false,"selected":<bool>,
 "worker_running":<bool>,"recovery_pending":<bool>,"source_error":<int>,
 "frequency_mhz":<u64>,"prepared_mhz":<u64>,"scale_percent":<u64>,"rows":<u64>,
 "sample_rate":<u32>,"samples_per_block":<u32>,"wire_block_bytes":<u32>,
 "code_bits":<u32>,"sample_storage_bits":<u32>,"width":<u32>,"height":<u32>,
 "pending_frequency_mhz":<u32>,"pending_scale_percent":<u32>,
 "display_session":{"active":<bool>,"plane_ready":<bool>,"content":"<str>",
   "generation":"<32hex>","video_order":<u64>,"background_order":0,
   "foreground_order":0,"native_gui":true,"requires_service_recovery":<bool>,
   "lifecycle":"<str>","prevent_idle":true,"input_exclusive":<bool>}}
```

`pluginloaderctl` 把它包在 `result` 里：`{"v":1,"id":N,"ok":true,"result":{…上面这个对象…}}`。
另有「未初始化」变体（`"stage":"native-engine-port"`，`analog_active:false`、没有 `prepared_mhz` 等字段）。

`phase` 的取值集合从二进制字符串看至少有
`starting / active / idle / held / recovering / failed / error / stopped / ready`；
**原代码只把 `phase == "active"` 当作成功判据**（配合 `analog_active`）。精确状态机迁移表未逆完（见附录 C）。

### 5.4 `_read_analog()` —— 读的到底是什么（`g3ops.py:791-843`）

它不是读某个文件，而是**三条 adb shell 命令 + 解析 JSON**：

```sh
# 1) ctl 可执行吗？
[ -x /blackbox/system/visor/bin/pluginloaderctl ] && echo yes || echo no      # timeout 20s
#    没有 → 返回 {"installed":false,"enabled":false,"selected":false,"phase":"","frequency_mhz":null}

# 2) /vendor 钩子还在吗（= 是否被恢复原厂）
ls /vendor/lib64/libvisor-boot-prep-* 2>/dev/null | wc -l                      # timeout 20s

# 3) 问守护进程要状态
/blackbox/system/visor/bin/pluginloaderctl invoke analog-video.status 2>&1    # timeout 40s
```

解析规则（逐条对应代码）：

1. 取输出里**第一个 `{` 到最后一个 `}`** 之间的子串做 `json.loads`（允许 ctl 打日志前缀）；
2. 如果 `data["result"]` 是 dict → 用它当 `body`，否则 `body = data`；
3. 找 `configuration` dict（先 body 后 data）→ 取 `frequency_mhz`；
   否则取 `body.frequency_mhz` / `data.frequency_mhz`；
4. `phase = body.phase or data.phase`；
5. `active = body.analog_active`（没有则 `data.analog_active`）；
6. 守护进程没响应（输出里没有 `{`）→ `installed:false, stale:(hooks==0)` + `note`。

返回 dict（Swift 里的 `AnalogStatus`）：

| 字段 | 来源 | 含义 |
|---|---|---|
| `installed` | `true` = **守护进程应答了**（不是「包已安装」） | 运行时在线 |
| `stale` | `hooks == 0` | 进程在跑但 `/vendor` 钩子已卸 → 重启后会失效 |
| `hooks` | `ls /vendor/lib64/libvisor-boot-prep-* \| wc -l` | 0 或 1（正常 1） |
| `enabled` | `body.enabled ?? data.enabled ?? true` | 设备 status 并不返回该字段 → **实际恒为 true**（原实现的宽松默认，Swift 建议去掉或改判） |
| `selected` | `body.selected or data.selected` | 是否已切到模拟输入 |
| `phase` | `phase` | 状态机阶段（"active" 为运行中） |
| `active` | `analog_active` | 画面是否真的在输出模拟信号 |
| `worker` | `body.worker_running` | 采集 worker 是否在跑 |
| `frequency_mhz` | configuration/body/data | 当前频点 |
| `raw` | stdout 前 600 字符 | 便于排错 |

`_runtime_alive()` 更简单：只要 `invoke analog-video.status` 的 stderr+stdout 里出现 `{` 就算活着
（`g3ops.py:538-542`）。

### 5.5 各任务的精确语义

| 任务 | 步骤 | 设备命令 | 超时 | 成功判据 | 失败处理 |
|---|---|---|---|---|---|
| `status`（查询） | 枚举 DUML + adb devices | `getprop ro.build.version.incremental`、`getprop ro.dji.build.version`、`dumpsys battery`、`_read_analog` | 20 s/项 | — | `error` 字段返回原因（`USB 已连接，ADB 未开启` / `没有检测到 G3 眼镜`） |
| `select`（开模拟） | 1.取 ADB 2.切换 | 见 §2.9 | 24 s 轮询 | `phase=="active"` 或 `analog_active` | 返回「切换请求已发出，状态未确认」 |
| `deselect`（停用） | 1.取 ADB 2.探活 3.source.set false | `invoke analog-video.source.set '{"selected":false}'` | 60 s | 只要 ctl 有输出就视为已发出 | ctl 不存在/无响应 → 「运行时未运行：请重新安装」；**不动运行时、不动 /vendor** |
| `frequency`（调频） | 1.校验 4000–6000 2.取 ADB 3.configuration.set 4.sleep 2 5.读状态 | `invoke analog-video.configuration.set '{"frequency_mhz":N}'` | 60 s | **不校验是否真的生效**，只打印 status | 范围外 → `ToolError("频点必须在 4000–6000 MHz")`；设备拒绝只打日志 |
| `verify`（验证） | 1.`acquire_adb(persistent)`（失败退回 ensure）2.tail 3 个日志 3.`_read_analog` | 见 §2.8 | 30–40 s | `status.installed == true` | 打印「没有读到插件状态，可能还没安装」 |
| `reboot`（重启） | 1.取 ADB 2.sysrq 重启 3.sleep 4 4.wait_back(150) | `sync; echo b > /proc/sysrq-trigger` | 10 s | 重新拿到 adb | 150 s 未回来 → 报错 |
| `detect`（检测） | 1.DUML/ADB 2.读固件/电量/analog | 同 `status` | — | — | 只读 |

### 5.6 与「设备是否启用」的关系

| 你想知道的 | 看哪里 |
|---|---|
| 插件包是否装着 | `/blackbox/system/visor/lib/plugins/analog-video/libanalog_video.so` 存在；或 `opkg status pluginloader-analog-video` |
| 运行时是否会开机加载 | `/vendor/lib64/libvisor-boot-prep-*` 存在 + `/vendor/default.prop` 含 `ro.boot.json` |
| 现在是否在跑 | `pluginloaderctl invoke analog-video.status` 有应答 |
| 现在是否输出模拟画面 | status 的 `analog_active`/`phase` 或 `_read_analog().active` |
| 是否被恢复原厂 | `_read_analog().hooks == 0`（且 `installed == false` 时 note 是「原厂状态」） |

---

## 6. 恢复原厂（G3Reset 流程）

### 6.1 「原厂状态」的精确定义

G3Reset 的判据（`reset.py:111-170,327-344`）：

1. `/vendor/default.prop` 的 sha256 **等于** `4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015`（210 B 原厂版，无 `ro.boot.json`）；
   - 被安装器改过的版本 sha256 = `acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41`（252 B）；
2. `/vendor/lib64/` 下 4 个 visor 文件**都不存在**：
   `libvisor-boot-prep-a7aee21c….so`、`libvisor-gui-boot-1c163e69….so`、`visor-gui.json`、`visor-default.prop.stock`；
3. `getprop ro.boot.json` 为**空**（这是只读属性，必须重启后才清掉）；
4. `ps -A \| grep -i visor` 无输出（没有 `pluginloaderd` 等进程）；
5. （`hooks` 模式不要求）`/blackbox/system/visor` 运行时树可以保留——那是「以后还能再打开」的状态。

### 6.2 G3Reset 模块

| 文件 | 作用 |
|---|---|
| `reset.py` | survey / backup / reset(hooks\|full) / verify / simulate + CLI |
| `core.py` | USB/DUML 原语 + ADB + **常驻 adb shell `Session`**（`adb -s <serial> shell`，用随机 marker 切分命令，避免新连接打断窗口）+ SELinux devmem 切换 |
| `vendor_stock/default.prop` | 内置原厂 default.prop（210 B，sha `4f9f…`） |

CLI：`python reset.py {survey|backup|reset --mode hooks|full [--yes]|verify|simulate}`
（`simulate` 用 `MockSession` 无设备跑一遍流程）。

### 6.3 `survey()`：只读体检

| 检查 | 设备命令 | 输出字段 |
|---|---|---|
| 固件/显示版本 | `getprop ro.build.version.incremental`、`getprop ro.build.display.id` | `firmware`、`build` |
| default.prop 哈希 | `sha256sum /vendor/default.prop` | `default_prop_state` ∈ `stock/modified/unknown/missing` |
| ro.boot.json 行 | `grep -q 'ro.boot.json=/vendor/lib64/visor-gui.json' /vendor/default.prop && echo yes/echo no` | `has_ro_boot_json` |
| 4 个钩子 | 逐个 `test -e` + `sha256sum` | `vendor_hooks[name] = {exists, sha, matches_expected}` |
| 运行时树 | `test -e /blackbox/system/visor` | `visor_runtime.tree` |
| 其它痕迹 | `ls -d /blackbox/system/visor.bak.* /blackbox/system/visor.offline-broken /blackbox/system/visor-update /blackbox/upgrade/visor-bootstrap-* /data/local/tmp/visor-offline* /data/local/tmp/package_visor.sh /data/export/exported/visor_evidence.json` | `visor_misc`（忽略含 `.disabled-` 的行）、`visor_misc_disabled` |
| 安装器暂存 | `test -e /data/local/tmp/g3ai` | `g3ai` |
| 设备内原厂备份 | `test -e /data/local/tmp/g3ai/default.prop.stock` 且 sha 匹配 | `device_stock_backup` |

派生结论：
- `active_mod = (default_prop_state != "stock") or 任一钩子存在` → 需要恢复；
- `runtime_present = 运行时树 或 其它痕迹 或 g3ai`；
- `full` 模式即使 `active_mod == false`，只要 `runtime_present` 仍会继续清理。

### 6.4 `reset()`：步骤（`reset.py:223-315`）

前置：`mode ∈ {hooks, full}`；若 `hooks` 且 `!active_mod` → 直接返回 `changed=False`
（`已经是原厂开机状态，不需要恢复`）。

```
0) SELinux → permissive（必须成功，否则 ResetError）
   core.set_permissive(session, True):
     读 32 位字 0x17B6648；只接受 0x01000100 或 0x01000000；
     写 0x17B6649 = 0x00；再读回校验。值不符合预期就拒写（安全边界）。
1) （仅 full）停进程 + 卸挂载：
   pkill -9 pluginloaderd pluginloader-bulk pluginloader-log-tcp
   umount /blackbox/system/visor/run; umount -l …
2) mount -o remount,rw /vendor
3) 准备原厂 default.prop 来源：
   优先 /data/local/tmp/g3ai/default.prop.stock（存在且 sha == 4f9f…）
   否则把内置 vendor_stock/default.prop 推到 /data/local/tmp/g3reset/default.prop.stock
        （推送前后都校验 sha，本机文件哈希不对就 ResetError）
4) 原子恢复 /vendor/default.prop：
   cat <stock_src> > /vendor/default.prop.g3reset.new
   chmod 644; chown root:root; chcon u:object_r:vendor_file:s0
   sync; mv -f ... /vendor/default.prop
   sha256sum 校验 == 4f9f…（否则 ResetError）
5) 移走 4 个钩子（不是删）：
   mkdir -p /data/local/tmp/g3reset/removed-<YYYYmmdd-HHMMSS>/
   for 每个存在的钩子: mv -f /vendor/lib64/<name> <stash>/<name>
   移走后 test -e 仍存在 → errors；哈希与预期不符 → errors（但照样留底）
6) sync; mount -o remount,ro /vendor
7) （仅 full）真删除：
   rm -rf /blackbox/system/visor /blackbox/system/visor.disabled-*
   for MISC_GLOBS 中存在的每个路径: rm -rf
   rm -rf /data/local/tmp/g3ai /data/local/tmp/g3ai.disabled-* /data/local/tmp/select_analog.sh
   settings put global adb_enabled 0        # 只改持久设置，不立即停 adbd
   sync
8) finally: SELinux → enforcing（写 0x17B6649 = 0x01，失败只记日志）
9) 再跑一次 survey()；若 default.prop != stock 或仍有钩子 → 记 errors
```

**关键差异（README 与代码不一致，以代码为准）**：`README.md` 说 full 模式把运行时树/痕迹
「改名为 `.disabled-<时间>`，不直接删除」，但 `reset.py:280-302` 实际是 **`rm -rf` 真删除**，
没有 rename。只有 `/vendor` 的 4 个钩子是 `mv` 到 `/data/local/tmp/g3reset/removed-*` 留底。
Swift 重写时请按代码行为（真删），或在产品文档里明确改回「改名留底」。

### 6.5 备份行为

- `backup()`（`reset.py:174-189`）在 reset 前（CLI 流程里自动跑）把
  `/vendor/default.prop` + 4 个钩子 `adb pull` 到本机 `G3Reset/backup/vendor-before-reset-<时间>/`，
  并写 `survey.json`。
- 设备侧留底：4 个钩子在 `/data/local/tmp/g3reset/removed-<时间>/`；
  原厂 default.prop 在 `/data/local/tmp/g3ai/default.prop.stock`（安装时备份的那份）。
- **注意**：`rollback_visor_hooks.sh` 用的是 `/data/local/tmp/default.prop.stock`（少了 `g3ai/`），
  与安装器实际备份路径不一致，属于潜在坑（见 §7.3）。

### 6.6 Analog RX 的 `reset` 任务如何编排（`g3ops._reset_inprocess` + `reset`，`g3ops.py:629-744`）

```
1) 进程内加载 G3Reset（打包版没有系统 python，不能起子进程）：
   sys.path 插入 G3Reset/；从 sys.modules 删掉 core/g3tool/reset（避免与 G3-Analog-Installer 的 g3core 冲突）；
   import reset / core
2) 取 serial：先 adb_devices()[0]；不在就 wait_back(90)（有 USB）或 ensure_adb()
3) session = core.Session(serial)          # 常驻 adb shell，所有命令走它
4) res = reset.reset(session, mode, log=ctx.log)     # mode 由调用方传入 hooks|full
5) finally session.close()
6) 重启：core.reboot(serial)（= set permissive + sync + sysrq b），sleep 4，wait_back(150)；
   serial 拿不到就跳过自动重启并提示手动重启
7) 恢复后验证：进程内 importlib 再载入 reset，调 verify_after(0, log=...)（自己开 session）：
   res.ok 由 §6.1 的 4 条判据决定
8) 返回摘要："已恢复原厂"（hooks）/ "已彻底恢复原厂"（full）
```

失败兜底：源码模式下如果进程内 reset 抛异常，会退化成子进程
`python -u reset.py reset --mode <mode> --yes`（打包版直接抛 `ToolError`）。

### 6.7 `verify_after()` 判据

```python
ok = (default_prop_state == "stock"          # sha 4f9f…
      and not any(hook exists)               # 4 个钩子都不在
      and not getprop("ro.boot.json")        # 只读属性已随重启清空
      and not visor_procs)                   # ps -A | grep -i visor 无输出
```
日志输出：`ro.boot.json 属性：…`、`visor 进程：…`、`恢复结论：✅ 已是原厂状态 / ⚠ 还有残留`。

---

## 7. 风险与回滚

### 7.1 高危点（Swift 版必须原样继承或明确改进）

| # | 风险 | 证据 | 建议 |
|---|---|---|---|
| R1 | **硬编码内核地址切 SELinux**：`0x17B6648/0x17B6649` 只对 build 38460 有效；写错地址 = 改任意内核内存 | `g3core.py:29-30,248-272`；G3Reset 会先读字校验，**g3core 不校验**（`set_selinux` 直接写） | Swift 版照抄 G3Reset 的做法：先读 32 位字，只接受 `0x01000100/0x01000000`，否则拒写；并保留固件门 |
| R2 | `/vendor/default.prop` 是**开机关键文件**：写坏/写一半 → 开机卡死；`ro.boot.json` 指向缺失的 JSON 时 GUI 可能起不来 | `device_install.sh:105-145`；`visor-removal` 里有「恢复 stock JSON」的逻辑 | 保持「临时文件 + chmod/chown/chcon + sync + mv」原子替换；写前必须已有原厂备份；失败立即 rollback |
| R3 | sysrq 硬重启 | `g3core.reboot()`：`sync; echo b > /proc/sysrq-trigger` | 可以改成 `reboot`（但设备上 `reboot` 可能被 selinux/init 限制；先实测） |
| R4 | `--force-reinstall --force-overwrite` + 不检查 opkg rc | `device_install.sh:66-80` | 解析 `rc=` 并把它纳入 RESULT 判定（原实现只看文件哈希） |
| R5 | 安装后设备**长期 permissive** | `/vendor` boot-prep 每次开机按 `boot-permissive-pa` 切 permissive | 产品层面必须告知用户；卸载（hooks 模式）后恢复 enforcing |
| R6 | `frequency` 只做 4000–6000 校验，设备 schema 是 5470–5945 | `g3ops.py:578-579` vs `libanalog_video.so` schema | 本地按 5470–5945 + 5 MHz 步进？设备 schema 没写 multipleOf，只有 min/max；按 min/max 挡 |
| R7 | `_read_analog().installed` 含义是「守护进程在线」，不是「包已安装」 | `g3ops.py:804-843` | Swift 里拆成 `daemonAlive` / `pkgInstalled` 两个字段 |
| R8 | `enabled` 字段设备不返回，g3ops 默认 `true` | `g3ops.py:836` | 不要用这个字段做判断 |
| R9 | 半装状态没有自动修复 | `install` 模式幂等但 `restore` 模式无入口 | 增加显式「设备端修复（restore 模式）」按钮 |
| R10 | ipk/脚本没有签名校验（opkg.conf `check_signature 0`） | `payload/opkg.conf` | 打包时用 §8 的 sha256 白名单校验本地资源；推送后再核对设备端 sha（原实现只核对 5 个 `/vendor` 文件） |

### 7.2 失败后的设备状态与恢复路径

| 失败阶段 | 设备状态 | 恢复 |
|---|---|---|
| 推送阶段失败 | `/data/local/tmp/g3ai` 部分文件 | 重跑 install（会重新推、size 校验） |
| opkg core 后失败 | `/blackbox/system/visor` 半个运行时、无启用标记 | 重跑 `device_install.sh`（install）；仍不行跑 `restore` 模式 |
| opkg 全部成功、写 `/vendor` 失败 | 运行时完整 + `/vendor` 部分钩子（可能 `default.prop` 未写 → 开机仍原厂） | 重跑 install；或 `rollback_visor_hooks.sh` + G3Reset |
| `default.prop` 写了但其他钩子缺失 | 开机 `ro.boot.json` 指向不存在的 JSON | 立即重跑 install 补齐；或 rollback 回原厂 |
| 重启后卡住 | 不确定 | 设备侧留底：`/data/local/tmp/g3reset/removed-*`、`/vendor/lib64/visor-default.prop.stock`；可跑 `rollback_visor_hooks.sh` |
| 恢复原厂失败 | 可能 default.prop 已换回但钩子还在（或反之） | 重跑 G3Reset；`survey` 会精确指出哪个不对 |

### 7.3 回滚手段

1. **`rollback_visor_hooks.sh`（项目自带紧急脚本）**
   ```
   busybox devmem 0x17b6649 8 0x00        # permissive
   mount -o remount,rw /vendor
   cp -f /data/local/tmp/default.prop.stock /vendor/default.prop.new   # 注意这个路径！
   chmod 644; chcon u:object_r:vendor_file:s0; sync; mv -f
   rm -f /vendor/lib64/visor-gui.json /vendor/lib64/libvisor-boot-prep-*.so \
         /vendor/lib64/libvisor-gui-boot-*.so /vendor/lib64/visor-default.prop.stock \
         /vendor/lib64/*.visor.new
   sha256sum /vendor/default.prop; ls -la /vendor/lib64 | grep -i visor
   mount -o remount,ro /vendor
   busybox devmem 0x17b6649 8 0x01        # enforcing
   ```
   坑：它从 `/data/local/tmp/default.prop.stock` 取原厂文件，**不是**安装器备份的
   `/data/local/tmp/g3ai/default.prop.stock`，设备上很可能没有——用它之前先 `ls` 确认，
   没有就手工 `cp /data/local/tmp/g3ai/default.prop.stock /data/local/tmp/default.prop.stock`。
2. **G3Reset（推荐）**：`hooks` 模式只撤 `/vendor` 注入（运行时保留，可快速重新打开）；
   `full` 模式额外删运行时/暂存并 `settings put global adb_enabled 0`（重启后 ADB 关闭，
   需要再用 DUML 打开才方便维修）。
3. **`visor_manual_start.sh`**：反向场景——开机没接管 GUI、但运行时还在时手工拉起。
4. **设备侧留底**：`/data/local/tmp/g3reset/removed-<时间>/` 的 4 个钩子可以 `mv` 回
   `/vendor/lib64/` 快速复活 visor（先 permissive + remount rw）。

### 7.4 对 Swift 实现的建议

- 把「**本地资源完整性**」做成启动自检：§8 的 sha256 清单写进 plist/代码常量，
  推送前校验本地、推送后校验设备端（`sha256sum` 或 `wc -c`）。
- 把「**设备端脚本**」当黑盒二进制：只校验哈希 + 执行 + 解析 `RESULT:`，不要用 Swift 重写它。
- 所有会写 `/vendor`、`sysrq`、devmem 的操作放在一个「危险操作」模块里，统一前置检查
  （固件 38460 / 电量 / 原厂备份存在 / SELinux 字合法）。
- 不要在用户没看到「恢复原厂会删除 `/blackbox/system/visor` 运行时」的情况下执行 full 模式。

---

## 8. payload 文件清单（路径 / 大小 / sha256）

> 基线目录：`engine/G3-Analog-Installer/payload/`（设备端 staging 目标是 `/data/local/tmp/g3ai/`）。
> 共 **15 个文件，10,960,209 B**。

### 8.1 payload（推送清单）

| # | 相对路径 | 大小 (B) | sha256 | 设备端落点 |
|---|---|---|---|---|
| 1 | `opkg` | 368,552 | `3e926122586e7cf96368d99a224ada148454a1373dfdfe57208fd26d42547a4f` | `/data/local/tmp/g3ai/opkg` |
| 2 | `opkg.conf` | 461 | `59b7577e5f862026c90d151640fe2772a4391ea5cd1d2b65346722c25a61f242` | `/data/local/tmp/g3ai/opkg.conf` |
| 3 | `ipk/pluginloader-analog-video_0.3.119_aarch64.ipk` | 4,054,194 | `9b607785daee503fd2104dda3a387a34931b30a4aff0889fe18bb1ef019fd45a` | `/data/local/tmp/g3ai/ipk/` |
| 4 | `ipk/pluginloader-bulk_0.2.22_aarch64.ipk` | 45,852 | `4a1ec910e61663425e5fb17d773128f40b8b91ffab3255ec024a809c3de19d8c` | 同上 |
| 5 | `ipk/pluginloader-core_0.3.239_aarch64.ipk` | 2,575,844 | `17fbf6a70f743995183631a43c41978d657c9d670708b585f1cd4874c07b01de` | 同上 |
| 6 | `ipk/pluginloader-goggles-ui_0.3.192_aarch64.ipk` | 975,924 | `8a8f02a542fa738493e152750c0e5d4bcf547c117a00d746f7228e06c32ffeaf` | 同上 |
| 7 | `ipk/pluginloader-log-tcp_0.1.11_aarch64.ipk` | 6,092 | `ec2ddc2ea99fe3b240d9953c873b6ff0584dc84b56ac9e12273cc0e4ea4140f8` | 同上 |
| 8 | `ipk/pluginloader-standard_0.3.239_aarch64.ipk` | 966 | `d104684394e3b71e944779bf80506d39e0f6f8e32773c8e4ab8a6609532052bc` | 同上 |
| 9 | `originals/dji_glasses` | 338,096 | `79a38d1c38e782e08e3aa33b5034c7f9ac4949e761921fbc1ccf0efdbb92a426` | `/data/local/tmp/g3ai/originals/` → 脚本再拷到 `$R/var/originals/` |
| 10 | `originals/dji_upgrade` | 72,272 | `edfac3693293cecd62b7e99b1e8486a7c05730942e696521869a6206a5cbec4e` | 同上 |
| 11 | `vendor/default.prop` | 252 | `acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41` | `/data/local/tmp/g3ai/vendor/default.prop` → 最终 `/vendor/default.prop` |
| 12 | `vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so` | 2,272,080 | `a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff` | 最终 `/vendor/lib64/` 同名 |
| 13 | `vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so` | 31,176 | `1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739` | 同上 |
| 14 | `vendor/lib64/visor-gui.json` | 218,238 | `a5176ce913149a5a627894f32eb5d44b5217e10fa2b8a7ea827d9de44b71c0f6` | 同上 |
| 15 | `vendor/lib64/visor-default.prop.stock` | 210 | `4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015` | 同上 |

说明：
- #12/#13 的文件名就是内容 sha256（`shasum` 已验证），`g3core.EXPECTED`/`device_install.sh` 里硬编码的也是同一组值；
- #11（252 B）是「原厂 210 B + `ro.boot.json` 一行」的修改版；原厂版是 #15（210 B）；
- #5 core ipk 里的 `share/gui-boot/libvisor-boot-prep.so`/`libvisor-gui-boot.so` 与 #12/#13 **逐字节相同**（同 sha256）——即 `/vendor` 钩子的来源就是 core ipk 的 `share/gui-boot/`。

### 8.2 安装脚本（不在 payload 目录，但同样推送/依赖）

| 相对路径（`engine/G3-Analog-Installer/` 下） | 大小 (B) | sha256 | 用途 |
|---|---|---|---|
| `scripts/device_install.sh` | 7,148 | `0f736d38d45a01f21afc6fb8e82368d0276b22441e8998a1b67c91fd8a1b6aae` | **正式安装脚本**（推送到 `/data/local/tmp/g3ai/device_install.sh`） |
| `scripts/install_visor_hooks_noreboot.sh` | 3,126 | `2d6f761a180503f222a6013930a1415b838790a762f47b0c2e64721a74c5e63d` | 旧脚本（staging `/data/local/tmp/maxg3-hooks`） |
| `scripts/restore_runtime.sh` | 3,404 | `116a0346bc52fb1094e0bcb035756ed4008b8c6b7e7dced1c646d4803d928be3` | 旧脚本（staging `/data/local/tmp/visor-offline`） |
| `scripts/rollback_visor_hooks.sh` | 1,105 | `4b4db57eff83f858136b55d97dd61c84de472f371abd30621ecbe84196c2b378` | 紧急回滚 |
| `scripts/visor_manual_start.sh` | 1,401 | `eb849214bd69ceda093e8331b26b4a24a263e0bace2d959aef28dcea8745294c` | 手工拉起运行时 |

Swift 打包建议：以 **`device_install.sh` 的 sha256** 作为「必须随 App 一起冻结」的常量
（版本升级时同步更新），推送后先 `sha256sum` 再执行。

### 8.3 参考实现源码（不是设备端 payload，但决定行为，建议钉版本）

| 文件 | 大小 (B) | sha256 |
|---|---|---|
| `engine/g3ops.py` | 39,053 | `9e9c45f8da2ab1b7dec50162da0e9534045c983c36485d9ed7a89e9170982235`（`VERSION="1.1.0"`；本规格即其行为） |
| `engine/G3-Analog-Installer/g3core.py` | 11,622 | `1d6a53b99ca2e5bcdbc647856f6ff43c2f38614e016982bd67d4ce92bff5721b` |
| `engine/G3-Analog-Installer/g3tool.py` | 9,683 | `af03cba8e755303f7831b5e10851ddea1ee0fbf61f162bf5390055ba4e82105c` |
| `engine/G3Reset/core.py` | 13,298 | `ed341d867e95bac679b521356c45d4de75c31dc2e284bdedc944bd46789537a8` |
| `engine/G3Reset/reset.py` | 21,581 | `d634f55f6c84017c0da9e6b779e9dd4e2852f250b2f833e962f9b3095124554e` |
| `engine/G3Reset/gui.py` | 10,184 | `c05ebdbe31e144298b9a0257b1b83d979c7cb06e4141cf40507564e6729813ad` |
| `engine/G3Flasher/engine.py` | 33,507 | `0c355ce1bbce1f0cf826d4c7ca0287451005945f8b9c5758d9ec9b0b68db6f4b` |
| `engine/G3Flasher/core.py` | 13,298 | 同 G3Reset/core.py |

### 8.4 设备端由脚本生成/校验的文件（不进 payload 清单，但属于完整性校验范围）

| 设备路径 | 来源 | 大小/内容 |
|---|---|---|
| `/data/local/tmp/g3ai/default.prop.stock` | 安装时从 `/vendor/default.prop` 备份 | 原厂 210 B（sha `4f9f…`） |
| `/blackbox/system/visor/etc/boot-entry` | 脚本 `printf` | `gui-v1\n`（7 B） |
| `/blackbox/system/visor/etc/boot-permissive-pa` | 脚本 `printf` | `scan:0x17B0000:65536\nallow:29020,35808,38460\n`（49 B） |
| `/blackbox/system/visor/var/state/enabled/{goggles-ui,analog-video,bulk,log-tcp}` | 脚本 `: >` + `chmod 000` | 空文件，`-0000000 root root`，普通文件、uid 0、无 g/o 写位 |
| `/blackbox/system/visor/run/preload/dji-glasses.list` | 脚本 `printf` | 两行绝对路径，goggles-ui 在前、analog-video 在后 |
| `/blackbox/system/visor/run/preload/modules.list` | 脚本 `printf` | `bulk\nlog-tcp\n` |
| `/data/local/tmp/select_analog.sh` | Mac 侧生成后 push | `#!/system/bin/sh` + 1~2 条 `pluginloaderctl invoke` |
| `/data/local/tmp/g3ai/install.log` | 脚本运行日志 | 每次清空 |

### 8.5 校验策略建议（给 Swift 打包器）

1. 启动时校验 §8.1/§8.2 全部 sha256，任一不符 → 拒绝安装（防止资源被替换）。
2. 推送阶段：沿用 Analog RX 的「`wc -c` 对比尺寸」；对 5 个 `/vendor` 文件再核对 sha256（脚本已做）。
3. 设备端脚本执行前：`sha256sum /data/local/tmp/g3ai/device_install.sh` 与常量比对。
4. 完成后：`_read_analog()` + `sha256sum /vendor/default.prop` 双重确认（前者证明运行时，后者证明注入）。

---

## 附录 A. 设备端 adb 命令速查

| 目的 | 命令 | 超时（原实现） |
|---|---|---|
| 设备列表 | `adb devices`（解析 `\tdevice` 行，排除 `List`） | 60 s（subprocess） |
| 读固件 | `adb -s S shell getprop ro.build.version.incremental` | 20–90 s |
| 读 DJI 版本 | `adb -s S shell getprop ro.dji.build.version` | 20 s |
| 读 ro.boot.json | `adb -s S shell getprop ro.boot.json` | 30 s |
| 电量 | `adb -s S shell "dumpsys battery 2>/dev/null \| grep -m1 'level:'"` / `cat /sys/class/power_supply/*/capacity` | 20 s |
| SELinux 模式 | `adb -s S shell "getenforce 2>&1 \|\| cat /sys/fs/selinux/enforce 2>&1"` | 90 s |
| SELinux permissive | `setenforce 0` → `echo 0 > /sys/fs/selinux/enforce` → `busybox devmem 0x17b6649 8 0x00` → `busybox chmod 0777 /data/local/tmp` | 90 s/条，每条后探针 |
| SELinux enforcing | `busybox devmem 0x17b6649 8 0x01`（+ `setenforce 1`） | 90 s |
| tmp 可写探针 | `(mkdir -p /data/local/tmp/g3ai && touch /data/local/tmp/g3ai/.probe && rm -f /data/local/tmp/g3ai/.probe) >/dev/null 2>&1 && echo PROBE_OK` | 90 s |
| 推送 | `adb -s S push <local> <remote>`（push 前 `mkdir -p <父目录>`） | 180–600 s |
| 尺寸校验 | `test -f <remote> && wc -c < <remote>` | 30 s |
| 跑安装脚本 | `sh /data/local/tmp/g3ai/device_install.sh; tail -40 /data/local/tmp/g3ai/install.log` | 900 s |
| 重启 | `sync; echo b > /proc/sysrq-trigger` | 10 s |
| 读插件状态 | `/blackbox/system/visor/bin/pluginloaderctl invoke analog-video.status 2>&1` | 30–40 s |
| 设频点 | `… invoke analog-video.configuration.set '{"frequency_mhz":N}' 2>&1` | 60 s |
| 开/关模拟 | `… invoke analog-video.source.set '{"selected":true\|false}' 2>&1` | 60 s |
| ADB 持久授权 | `/blackbox/system/visor/libexec/visor-device-access persistent` | 15–60 s |
| 还原 `/vendor` ro | `mount -o remount,ro /vendor` | 60 s |
| 读日志 | `tail -6 /blackbox/system/visor/var/log/{boot-shim,gui-boot,preload-shim}.log` | 90 s |
| 插件进程 | `ps -A \| grep -i visor \| grep -v grep \| head -5` | 30 s |
| 清理测试身份（刷写） | `upgrade_test config --reset` | 60 s |

## 附录 B. 设备文件系统全景（安装完成后）

```
/vendor/
  default.prop                                      ← 252 B 修改版（+ro.boot.json）
  lib64/
    libvisor-boot-prep-<sha256>.so                  ← 2,272,080 B 注入钩子
    libvisor-gui-boot-<sha256>.so                   ← 31,176 B 注入钩子
    visor-gui.json                                  ← 218,238 B GUI 配置（self_lib 注入）
    visor-default.prop.stock                        ← 210 B 原厂 default.prop 副本

/blackbox/system/visor/                             ← 运行时树（ipk 安装）
  bin/{opkg,pluginloaderctl}
  sbin/{pluginloaderd,pluginloader-bulk,pluginloader-log-tcp}
  lib/{libpluginloader.so,libpluginloader-shim.so,libvisor-upgrade-guard.so}
  lib/core/components/goggles-ui/libgoggles_ui.so
  lib/plugins/analog-video/{libanalog_video.so,libanalog_loader.so}
  libexec/…（31 个：lifecycle/boot/gui-boot/service-manager/visor-device-access/…）
  etc/{opkg.conf,security.conf,boot-entry,boot-permissive-pa,native-ui-theme.json,plugins/*,keys/*}
  share/{core,plugins,device-profiles,feature-contracts,gui-boot,licenses,include}
  var/log/{boot-shim.log,gui-boot.log,preload-shim.log,handoff.log,core-restart.log}
  var/state/enabled/{goggles-ui,analog-video,bulk,log-tcp}   ← 空文件 mode 000
  var/state/reboot-required, reboot-target-core（可选）
  var/originals/{dji_glasses,dji_upgrade}                     ← 原厂二进制副本
  var/opkg/{status,info,lists,cache,tmp}
  var/install/{inbox,processing,archive,quarantine,receipts}
  var/recovery/{safe-mode?,boot-attempts?}
  run/{control.sock,preload/*.list,services/,gui-<bootid>-<pid>.{ready,loaded}}
  etc/plugins/analog-video.state（8,192 B）/ analog-video.s2.lock（0 B）

/blackbox/system/bootstrap/bin/boot_handoff.sh      → symlink 到 visor-boot-handoff
/blackbox/system/boot.d/50-pluginloader.sh          → symlink 到 pluginloader-boot
/blackbox/system/visor-update/                      ← 升级检查点（可选）
/blackbox/upgrade/visor-bootstrap-*                 ← visor 引导备份（可选）

/data/local/tmp/g3ai/                               ← 安装 staging（永久保留，G3Reset 会用）
  opkg, opkg.conf, install.log, default.prop.stock, device_install.sh
  ipk/*.ipk（6）, originals/{dji_glasses,dji_upgrade}
  vendor/default.prop, vendor/lib64/*（4）
/data/local/tmp/select_analog.sh                    ← 切换脚本
/data/local/tmp/g3reset/removed-<时间>/             ← 恢复原厂时移走的 4 个钩子留底
/data/export/exported/visor_evidence.json           ← 安装证据（可选，full 模式删）
```

## 附录 C. 未决问题 / 待真机核对

1. **`phase` 状态机未逆全**：字符串里能看到 `idle/starting/active/held/recovering/failed/error/stopped/ready`，
   但没有找到完整的迁移表；原实现只依赖 `phase=="active" || analog_active`。Swift 版建议同样只用这两个判据。
2. **`libvisor-boot-prep-*.so` 的加载点**：能确认导出 `visor_boot_prepare_v1`、文件名含内容 sha256、
   由 `visor-gui-files` 负责安装；但固件里 dlsym/调用的具体位置不在本包内（推断为固件启动早期约定）。
3. **`analog-video.state` 二进制格式**（`AVSTATE1` + 8,192 B）：没有解析出字段布局；
   原实现从不读写它（只由插件自己维护），Swift 侧也不用碰。
4. **`pluginloaderctl` 的 `params` 省略行为**：`invoke status`（无参数）能工作，但格式串显示
   `params=%s%s%s%s`，未确认无参时是省略字段还是发 `null`。建议 Swift 只发 object/array。
5. **`enabled` 字段**：status 的格式串里没有 `enabled`，g3ops 默认 `True`；是否另有命令返回，未找到。
6. **`installed` 的精确语义**：只代表「daemon 应答」，不代表包已安装；包状态应另用
   `pluginloaderctl package status`/`opkg status` 判断（原实现没做）。
7. **频点 schema 无 `multipleOf`**：设备 schema 只有 `minimum:5470, maximum:5945`；
   实际硬件支持的步进/带宽（`BAND %c`）未在 status 中暴露。
8. **`reset` full 模式与 README 不一致**（代码 `rm -rf`，文档说 rename `.disabled-`）；
   请按代码实现或先确认真机行为。
9. **`rollback_visor_hooks.sh` 的备份路径**（`/data/local/tmp/default.prop.stock`）与安装器
   （`/data/local/tmp/g3ai/default.prop.stock`）不一致，未在真机验证哪一个一定存在。
10. **G3Flasher 未验证成功**：README 自述「没有任何一台真机成功刷完」，`ret=214` 被拒；
    本文只把它当「刷 01.00.1600 的尝试路径」，Swift 版若要集成请先看 `G3Flasher/README.md`
    的风险章节（电池 <20% 拒绝、dm-verity 分区不可逆、策略矩阵 ①~⑤）。

---

## 9. App 侧实现映射（本次落地）

本规格已按 Swift 在 `Goggles3 Toolkit.app` 内重建，载荷随 App 打包：

| 规格章节 | Swift 实现 |
|---|---|
| 载荷打包与校验（§8） | `ThirdParty/AnalogRX-Plugin/`（含 `manifest.sha256`）→ 构建时复制到 `Resources/analog/plugin/`；`AnalogInstaller.pluginVerifyPayload()` 逐文件 sha256 校验 |
| 安装 9 步（§2） | `Sources/G3AnalogCore/AnalogRXPlugin.swift` → `pluginInstall(frequencyMHz:)` |
| 设备端 `device_install.sh`（§3） | 原样打包 `Resources/analog/plugin/scripts/device_install.sh`，`pluginPushPayload()` 按 §2 的推送清单落到 `/data/local/tmp/g3ai/` |
| 控制接口（§5） | `pluginStatus()`（§5.4 字段）、`pluginSelectAnalog()`、`pluginDeselectAnalog()`、`pluginSetFrequency()` |
| 恢复原厂 hooks/full（§6） | `pluginRestore(full:)`：恢复原厂 `/vendor/default.prop`（sha `4f9f2793…`）、移走 4 个钩子到 `/data/local/tmp/g3reset/removed-<时间>/`；`full` 额外删 `/blackbox/system/visor`、visor 痕迹与 `adb_enabled=0` |
| 前置条件（§1） | `pluginAcquireADB()`（DUML 使能 + visor `visor-device-access persistent`）、固件门 `38460`、SELinux permissive（优先用 `App 自带的 selinux_permissive.py` 扫描校验，退路 devmem 前先读 `0x17B6648` 字校验，符合 §7 R1） |
| 频点校验（§7 R6） | `pluginSetFrequency()` 按设备 schema `5470–5945 MHz` 挡 |
| 打包/构建 | `scripts/build-app.sh`（`rsync ThirdParty/AnalogRX-Plugin` → `Resources/analog/plugin`） |
| 独立下载版 | `Sources/AnalogRXInstaller/`（裁剪版 App：只带 adb + DUML + 载荷）、`Packaging/AnalogRX-Installer-Info.plist`、`scripts/build-installer-app.sh`、`scripts/package-dmg.sh` |
| 站点分发 | `aerocrafter.me/projects/analogrx`（macOS DMG + Windows 商店入口）；发布流程见 `docs/RELEASE.md` |

无界面调试入口：`g3-analog --plugin-status|--plugin-verify|--plugin-install [--mhz N]|--plugin-select [--mhz N]|--plugin-deselect|--plugin-frequency N|--plugin-restore|--plugin-restore-full`
（`--resources "dist/Goggles3 Toolkit.app/Contents/Resources/analog"`）。

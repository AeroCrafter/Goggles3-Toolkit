# Visor Companion 逆向侦察记录

日期：2026-12-07。样本：Visor Companion 0.1.20 macOS DMG，来自 `https://visor.technology/v1/companion/download?platform=macos`（未登录、未购买插件，仅下载公开安装包）。

## 组成

| 部件 | 类型 | 说明 |
|---|---|---|
| `Visor Companion`（MacOS/） | universal Mach-O（x86_64 + arm64，391 KB） | 启动器，拉起 Helper；`--verify` 可校验内嵌 runtime 而不访问 USB |
| `Helpers/visor-companion` | arm64 Mach-O（3.34 MB），Rust（tokio + libusb + hyper/reqwest + rustls） | 实际的 USB 桥、文件传输与云中继代理 |

Helper 内**未内嵌**任何 ELF / gzip / ustar / zip 载荷；`Resources/runtime.sha256`（`810fab1d…828a0`）校验的就是 Helper 自身。

## 云端中继

- 配对/中继接口：`/v1/pairing/discover`、`/v1/relay/start`、`/v1/relay/poll`、`/v1/relay/alive`；本地监听 `127.0.0.1:17843`。
- 状态字段：`goggles_sn`、`visor_version`、`visor_installed`、`waiting_for_goggles`、`connected`、`user_code`、`pairing`、`active_installation`、`usb_problem`、`device_status` 等。
- 网页端（visor.technology 的 Live Management）负责设备分析、安装、恢复与插件策略；Companion 只做透传和本地 USB 操作。UA：`VisorCompanion/0.1.20`。

## USB 传输模型（libusb，DUSS 通道）

Helper 通过 libusb 认领眼镜的 **DJI DUSS 私有 USB function**（对应 `RECON-USB.md` 里的厂商批量接口 3–7）。传输原语：

- 通道：`bulk.open` / `bulk.exchange` / `bulk.close`、`bulk-stream`、`usb.release`
- 设备身份：`stock.identity`（“DUSS function identity string could not be read”）
- 暂存与启动：`stock.stage.begin` / `stock.stage.commit` / `stock.stage.abort` / `stock.stage.small`、`stock.read`、`stock.discard`、`stock.bootstrap.launch`
- 其他：`uml.send`（DJI 模块加载类消息）、`DecodeUpgrade`（解析 DJI 升级包读取身份/版本）

文件传输：分片上传 → 接收方逐片 ACK、超时重传 → 末片 MD5 校验；有总大小上限和暂存文件名策略；bundle 为 USTAR 归档，启动前做 sha256 校验。

### 协议分层（待真机固化）

- **DUSS 批量传输层**：libusb 在私有接口 3–7 上的 bulk 裸传输，原语为 `bulk.open / exchange / close`、`bulk-stream`。帧头、长度、序号、校验字节布局尚未从 stripped Rust helper 里定位；旧版 `comm_dissector` 的 DUMLv1/Wireshark 解析只作字段含义参考，不能直接套到当前 bulk 通道。
- **DUML 模块消息层**：`uml.send` / `DumlCommand` / `DumlDispatchResult` 是封装在 bulk 通道里的 DJI 模块命令（cmdSet / cmd / seq / 载荷 / CRC）。helper 符号名 `DispatcherBulkChannel`、`PendingStockRead` 说明命令与异步应答按序号配对。
- 真机只读探测的前置条件：先在静态二进制里定位构造/解析帧的函数，固化字节布局；再发身份/读类命令，不触发 `stock.stage.*` 与 `stock.bootstrap.launch`。

## 眼镜端环境（从 Helper 的 shell 字符串还原）

眼镜跑 Android/Linux，Companion 拿到通道后通过 bootstrap 拉起 `/system/bin/sh`：

- 属性：`ro.product.device`、`ro.build.version.incremental`、`/system/build.prop`
- 工具：`/system/bin/sh`、`/system/xbin/busybox`、`/system/xbin/busybox sha256sum`
- 路径：
  - `/blackbox/system/sys_perf/`（含 `emmc_index`、`ktop.log.*`）
  - `/blackbox/upgrade/visor-upload-launch`
  - `/blackbox/export_tmp/`
  - `/data/export/exist/`、`/data/export/exported/visor_evidence.json`、`/data/export/imported/`
  - `/tmp/visor-stock-bootstrap.owner`
- 自检：`/proc/mounts`（/system、/vendor 只读校验）、`/proc/self/cgroup`（cpu/cpuacct）、`/acct/tasks`、`/dev/cpuctl/tasks`

## 关键判断

1. **Companion 里没有任何模拟图传逻辑**：全文检索 `analog / sdr / radio / channel / frequency / 5.8 / receiver / demod / tuner` 均无业务命中。模拟 SDR 解码、搜台、频段切换全部在**眼镜端插件 bundle** 内；该 bundle 由 visor.technology 在账号/购买后下发，公开安装包里拿不到。
2. **Companion 已证明可行的边界**：出厂固件的眼镜上，DUSS 批量通道可以被外部程序认领，握手后可暂存归档、校验并拉起 bootstrap shell。这是向眼镜端写入并运行自研代码的入口线索。
3. **射频基带怎么被复用，仍是未知**：插件内部读的是哪个驱动节点、哪块接收缓冲、怎么写频点，需要拿到插件 bundle 或眼镜端文件系统才能定位。
4. **官方固件模块已抓到，但主模块解不开**：Assistant 2 在眼镜在线时把 3 个 IM*H 模块落到本地缓存；主模块 `ZV90` 用未公开的轮换 UFIE 密钥加密，公开工具链无法解密。详见 `RECON-FIRMWARE.md`。

## 尚未打通的获取路线

- **路线 A：固件静态解包（已部分执行，卡在加密）**：缓存模块已复制到 `recon/firmware-cache/`；IM*H v2 容器可解析，但主模块密钥未公开。后续需要等明文镜像流出或新泄露密钥，再定位 O4 基带、射频控制节点字符串与符号。
- **路线 B：Visor 插件 bundle**：登录 visor.technology 账号后，从 Live Management 的安装流量里抓插件归档（USTAR + sha256），解包分析其射频访问方式。需要账号与已购插件。
- **路线 C：眼镜端文件系统**：若复用 Companion 的 bootstrap 通道在出厂机上拿到 shell，可直接枚举 `/system`、`/vendor`、`/blackbox` 下的射频驱动与节点；门槛是复现 DUSS 握手与 bootstrap 校验。

## 复现命令

```sh
# 解包公开 Companion（DMG）
hdiutil attach companion.dmg -readonly -nobrowse -noverify

# Helper 字符串分类检索
strings -n 4 visor-companion > helper_strings.txt
grep -iE "bulk|stock\.|uml\.|DUSS|blackbox|/system|/data/export" helper_strings.txt
```

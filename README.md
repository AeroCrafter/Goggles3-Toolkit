# Goggles3 Toolkit

在 Mac 上通过 USB 观看、全屏显示和录制 DJI Goggles 3 的实时画面。App 会识别设备，在停播或断开时释放 USB。视频在本机解码。当前支持一副眼镜，Mac 需要运行 macOS 14 或更新版本。

## 下载

- **下载页**：<https://aerocrafter.me/projects/analogrx>
  - macOS：`AnalogRX-macOS.dmg`（15.1 MB，macOS 14+ / Apple Silicon；ad-hoc 签名，
    首次打开需右键 → 打开，或 `xattr -dr com.apple.quarantine "/Applications/Analog RX Installer.app"`）
  - Windows：`AnalogRX-Windows.exe`（45.4 MB，商店助手原包改名，Windows 10/11；
    需要商店账号领取免费授权）
  - 两个文件托管在 GitHub Releases，点按钮直接下载文件（不经过商店页面）：
    <https://github.com/AeroCrafter/analog-rx/releases/latest>
  - （备选）以后要改回自己域名直链，用 R2 方案：见 [docs/DOWNLOADS-R2.md](docs/DOWNLOADS-R2.md)。
- **完整工具箱（macOS）**：`bash scripts/build-app.sh` → `dist/Goggles3 Toolkit.app`
  （投屏 / 录制 / FCC / 自研内部 SDR 实验 + Analog RX 插件安装）

下载用的 macOS 安装器是工具箱的裁剪版（只带插件安装/控制/恢复所需资源，约 15 MB）：

```sh
bash scripts/build-installer-app.sh          # → dist/Analog RX Installer.app
bash scripts/package-dmg.sh                  # → dist/AnalogRX-macOS.dmg
bash scripts/prepare-downloads.sh            # → dist/downloads/{AnalogRX-macOS.dmg,AnalogRX-Windows.exe,SHA256SUMS}
```

发布流程（改版本号 → 重打包 → 传到个人网站 → 校验线上哈希）见 [docs/RELEASE.md](docs/RELEASE.md)。

## 投屏

1. 打开 `dist/Goggles3 Toolkit.app`，用 USB 数据线连接已开机的 Goggles 3。如果 DJI Assistant 2 正占用 USB，在它空闲时退出。
2. **5D 按键向后推**打开快捷菜单（不是 Settings），选 **Share Liveview to Mobile Device via Wi-Fi / 通过 Wi-Fi 分享图传画面至移动设备**，开启或 Join。该开关启用 App 使用的视频分享。
3. 没有连接飞行器时，进 **设置 → 相机 → 高级相机设置**，打开 **Camera View Recording / 实景画面录制**，这样眼镜自己的画面会被分享。
4. 让 PC 识别眼镜：进 **设置 → 关于 → OTG Wired Connection / OTG 有线连接** 模式（部分固件会显示为 USB 模式选择）。
5. 点击 **开始投屏**。

> 频道菜单不在 Settings 里：主菜单 → **Transmission / 图传** → **Pilot** → Channel Mode → Manual。FCC 下 40/60 MHz 应有 3 个频道。官方手册参考：[Goggles 3 User Manual](https://dl.djicdn.com/downloads/DJI_Goggles_3/DJI_Goggles_3_User_Manual_EN.pdf)。

点击 **全屏** 只显示画面和退出控件，可按 Esc 退出。

> **已验证**：G3 fw 01.00.1400/1600 上 USB 实时画面为 1920×1080，能直接看到原厂菜单；
> 关键是先在眼镜里打开 OTG 有线连接 + **5D 向后拨** 的 LiveView sharing（名字虽写 Wi-Fi，视频走 USB）。
> 验证截图见 `docs/evidence/liveview/liveview-working.png` 和 `liveview-menu-231941.png`。

## 录制

先点 **选择保存文件夹**。App 会记住该位置。在投屏时点 **开始录制**，然后点 **停止录制**，即可把收到的画面保存为无声的 H.264 MP4。拔线或停止投屏也会结束录制并保存已收到的画面。可点 **在访达中显示最近录制** 找到文件。

## 眼镜端播放与固件

本版通过 USB 接收。DJI 官方的无线分享功能将眼镜画面发给手机端 DJI Fly。DJI 的公开接口未提供把 Mac 桌面实时送入 G3、用眼镜控制 Mac 或通过蓝牙传视频的入口。眼镜可通过 microSD 播放 H.264 或 H.265 编码的 MP4 和 MOV。[DJI Goggles 3 常见问题](https://www.dji.com/goggles-3/faq)

原厂固件不支持模拟接收。App 提供打开 DJI Assistant 2 的官方固件管理入口。[DJI Goggles 3 下载中心](https://www.dji.com/goggles-3/downloads)

> 本仓库已用**自研的 Mac 侧刷写工具 + 开源设备端 SDR 载荷**打通了 G3 内部射频的模拟接收，
> 不依赖市面上的付费插件，详见 [docs/ANALOG-FLASH.md](docs/ANALOG-FLASH.md)。

## 模拟图传接收（G3 内部 SDR 一键安装）

G3 内部的 Sparrow2 射频 die 可以被重编程为 5.8 GHz 模拟接收机：保留原有天线与射频前端，在
Cortex-M7 AP 上运行自研 hook，在 E3T Linux 上运行 FM-CVBS 解码守护进程，并在眼镜 UI 里显示
**ODJI** 模拟菜单。已经在真机 **Goggles 3 / 固件 01.00.1600 / build 38460** 上验证：DUML 开 root ADB、
可逆的 Sparrow2 AP hook 注入、47 通道扫描、实时频谱/瀑布画面、5/5 UI 模组加载。

全部改动是**易失的**（AP ITCM/SHARERAM，不写分区），眼镜断电重启即恢复原厂数字链路与原厂 UI。

### 固件覆盖与安全校验

- 已验证：**G3 / e3t_zv902 / fw 01.00.1400、01.00.1600**，以及 **N3 / e3t_zv300 / fw 01.00.0900**。
- bringup 在写 hook **之前**会先读 Sparrow2 AP 的 `do_system_init[omc_init]` 槽并与 profile 比对：
  G3 在 `0x894` 期望 `0000a625`，N3 在 `0x88C` 期望 `00028781`。不匹配立即中止，不写 flash、不改分区，
  断电重启即完全恢复；所以遇到的未知 G3 固件是**安全拒绝**，不会变砖。
- 新固件需要新增它的 AP layout profile；`0x51000` 这个空闲 ITCM hook 地址是共用的，变的是
  `do_system_init` 表槽位。App 状态行会同时显示 Android build（如 38460）和 SDR 模块版本
  （`ro.dji.build.version`，如 10.00.67.17），便于判断。

**推荐用 App**：打开 `dist/Goggles3 Toolkit.app`，侧边栏「模拟接收（内部 SDR）」面板会显示眼镜
状态，点 **一键安装模拟接收** 即可（载荷、`adb`、DUML 开启器都已打包进 App）；点 **恢复原厂**
可随时回到原厂 UI。App 只要求系统自带 Python 3 用于一次性 bringup 脚本。

> **fw1600 当前限制**：App 的「一键安装」通过 su 域手动启动第二个 `dji_glasses` 来加载 UI 模组；
> 这条路径在部分启动时会 DSP/display 初始化失败（`ss_dsp_framework_init` /
> `duss_event_create_client failed`），表现为没有 1920×1080 显示 surface，模拟 overlay 和
> 「状态→切换→选择机型」里的 ANALOG 行不显示。SDR 接收、扫描、解码本身不受影响。
> 把模组注入 **init 启动的原厂 UI 进程**（ptrace/frida，或 disable-verity 后在 init rc 加
> LD_PRELOAD 包装）是下一阶段，详见 [docs/UI-INTEGRATION-PLAN.md](docs/UI-INTEGRATION-PLAN.md)
> 和 [docs/ANALOG-UX-SPEC.md](docs/ANALOG-UX-SPEC.md)。

命令行方式（等价、便于调试）：

```sh
recon/venv/bin/python tools/analog/g3_analog_flash.py        # 一键：ADB -> bringup -> 守护进程 -> UI 模组
recon/venv/bin/python tools/analog/g3_analog_flash.py --status
```

App 面板与真机验证截图见 [docs/ANALOG-FLASH.md](docs/ANALOG-FLASH.md)。

眼镜端：长按 **BACK > 1.2 s**（或点侧边栏 **ODJI**）打开模拟菜单，`DIGITAL ↔ ANALOG` 切换、
选频道/搜索；模拟 VTX 上电后即可出画面。恢复：`adb shell 'pkill -x s2_sdr_daemon; setprop ctl.start dji_glasses'`
或直接断电重启。

设备端载荷为 vendored MIT 代码（[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI)），本仓库提供
macOS 重建脚本与预编译产物：`bash scripts/build-analog-payload.sh`。完整逆向说明、证据、风险与
未完成项见 [docs/ANALOG-FLASH.md](docs/ANALOG-FLASH.md)。

## Analog RX 插件（macOS 安装器，持久安装）

侧边栏「Analog RX 插件（Derek）」把我们在 **商店**（`https://fivasystem.top/`）
发布的 Analog RX 插件直接装进眼镜：载荷从官方 Windows 安装器 `FIVAHelper.exe` 解出后
随 App 打包（`ThirdParty/AnalogRX-Plugin`，约 10 MB），Mac 上不再依赖 Windows 助手。

- **和上面的「模拟接收（内部 SDR）」是两条路线**：上面的自研注入是易失的（断电恢复，
  显示/DSP 依赖 process 状态）；Analog RX 插件是**持久安装**：opkg 装 `pluginloader` 运行时到
  `/blackbox/system/visor`，并在 `/vendor` 写 5 个开机钩子，开机即进 visor GUI + Analog RX
  菜单（调频/频道、一键搜索、DVR）。两条路线互斥：点「安装 Analog RX 插件」会先停掉 SDR 守护进程。
- **要求**：G3 / `e3t_zv902` / **fw 01.00.1600（`ro.build.version.incremental=38460`）**；
  root ADB（App 会先用 DUML 打开）；电量建议 > 20%，安装最后会自动重启一次。
- **插上就刷**：独立安装器和 Toolkit 都默认开启「插上 USB 自动刷写」——检测到支持固件且
  未安装的眼镜后，自动完成 DUML 开 ADB → permissive → 推送 → 安装 → 重启 → 验证 → 切模拟；
  每次连接最多自动尝试 2 次，装好后不会重复。也可以关掉开关手动点「一键刷写插件」。
- **按钮**：`安装 Analog RX 插件`（校验内置载荷 → permissive → 推送 → 设备端 `device_install.sh`
  → 重启 → 验证 `pluginloaderctl` → 切到模拟）；`切到模拟 / 切回原生`；
  `设置频点`（5470–5945 MHz，设备端 schema 支持的范围）；`恢复原厂（卸钩子）`；`彻底恢复原厂（删 visor 运行时 + 关 ADB）`。
- **恢复**：只卸钩子 = 恢复原厂 `/vendor/default.prop`（sha `4f9f2793…`）并把 4 个
  `libvisor-*` 钩子移到 `/data/local/tmp/g3reset/removed-<时间>/`，重启后回到原厂 UI；
  彻底恢复 = 再删 `/blackbox/system/visor` 与 visor 痕迹，并 `adb_enabled=0`。
- **打包**：`bash scripts/build-app.sh` 会把 `ThirdParty/AnalogRX-Plugin/` 复制到
  `Goggles3 Toolkit.app/Contents/Resources/analog/plugin/`；独立下载版用
  `bash scripts/build-installer-app.sh`（→ `dist/Analog RX Installer.app`）和
  `bash scripts/package-dmg.sh`（→ `dist/AnalogRX-macOS.dmg`）。
  App 安装前用 `manifest.sha256` 逐个文件校验，载荷被改动会拒绝安装。
- 参考研究（第二来源，Windows 的 OpenGoggles / 持久 root 思路）见
  [docs/OPEN-GOGGLES-STUDY.md](docs/OPEN-GOGGLES-STUDY.md)；
- 逆向出的精确安装/恢复/控制命令、ipk 清单与风险见 [docs/ANALOG-RX-PLUGIN-SPEC.md](docs/ANALOG-RX-PLUGIN-SPEC.md)；
  与自研路线的架构对比、复盘和下次逆向的 Playbook 见 [docs/RETRO-ANALOG-RX-VS-DIY.md](docs/RETRO-ANALOG-RX-VS-DIY.md)；
  可复用的解包/校验工具与设备安全纪律见 [tools/reverse/README.md](tools/reverse/README.md)；
  载荷来源、宿主安装器哈希与归属见 `ThirdParty/AnalogRX-Plugin/NOTICE.md`。

命令行等价（App 里同一套逻辑，便于无界面调试/真机验收）：

```sh
swift build --product g3-analog
BIN="$(swift build --show-bin-path)/g3-analog"
RES="dist/Goggles3 Toolkit.app/Contents/Resources/analog"
"$BIN" --resources "$RES" --plugin-verify              # 校验 App 内置载荷
"$BIN" --resources "$RES" --plugin-plan                # dry-run：打印安装计划（不碰设备）
"$BIN" --resources "$RES" --plugin-plan-restore        # dry-run：恢复计划（卸钩子）
"$BIN" --resources "$RES" --plugin-plan-restore-full   # dry-run：彻底恢复计划
"$BIN" --resources "$RES" --plugin-status              # 读插件/钩子/运行时状态
"$BIN" --resources "$RES" --plugin-install --mhz 5865  # 安装（会重启眼镜）
"$BIN" --resources "$RES" --plugin-select --mhz 5865   # 切到模拟
"$BIN" --resources "$RES" --plugin-deselect            # 切回原生画面
"$BIN" --resources "$RES" --plugin-frequency 5865      # 只改频点
"$BIN" --resources "$RES" --plugin-restore             # 恢复原厂（卸钩子）
"$BIN" --resources "$RES" --plugin-restore-full        # 彻底恢复（删运行时 + 关 ADB）
```

## 眼镜工具箱：FCC / GPS / Mac 侧模拟控制

侧边栏「模拟接收（内部 SDR）」面板下方新增：

- **一键 FCC + 关 GPS**：在 microSD 卡根目录写入 0 字节的 `ham_cfg_support`（FCC/HAM 解锁文件），同时关闭眼镜 GNSS 接收。两者互不影响，也不改动 SDR 载荷。
- **GPS 关闭 / 恢复**：通过 Unisoc GNSS 的 `gnss_power_enable` 电源门控实现。`dji_sys` 会周期性重新打开电源，因此 App 用一个每 200 ms 写 0 的 keeper 进程保持关闭；恢复时杀掉 keeper 并写 1。可逆、无需重启、与模拟刷写不冲突。
- **FCC 写入 / 移除**：`ham_cfg_support` 必须放在 **microSD 卡根目录**，眼镜重启时由原厂服务读取。**128 MB 卡足够**（文件是 0 字节）；实测 120 MB 卡能被 G3 挂载到 `/mnt/media_rw/sdcard0`。但 G3 的 `su` 域不能写这个挂载点，所以 App 提供两条路：
  1. **SD 卡插 Mac**：点「写入 FCC（SD 卡插 Mac）」，选择卡根目录，App 写 0 字节文件；插回眼镜后断电重启。exFAT/FAT32 都可写；如果 macOS 只读挂载，先用磁盘工具启用写入。
  2. **眼镜 USB 存储模式**：如果眼镜已通过 USB 大容量存储导出 SD（Mac 出现可移动卷，例如 `/Volumes/1`），FCC 向导会直接列出该卷，选它写入即可，**不用拔卡**；写完 `diskutil eject` 后在眼镜里退出存储模式/重启。
  2. 设备端直写（`--fcc on`）：仅在 adbd 对卡有写权限时可用，当前 1600 会被 SELinux 拒绝，会给出提示。
- **FCC 重启后是否保持**：解锁文件在 SD 卡根目录，原厂服务会在开机时**尝试**读取；写入一次后，重启/断电不会删除文件。但社区反馈部分 v01.00.1000 之后的固件可能忽略该文件，需实测确认；App 的「记录 FCC 已启用」只是 `/data` 状态标记（设备端读不到 SD 时用于显示）。可选「国家码 US（持久）」会写 `persist.sys.country_code=US`，重启保持，作为区域提示。

### App 内的 FCC 写入向导（一步一步，点“下一步”）

面板里 **FCC / HAM（microSD）** 区域的 **「FCC 写入向导（SD 卡插 Mac / USB 存储模式）」** 会按 5 步引导，
不需要先开 ADB，也不需要眼镜在线：

1. **断电取卡**：先给眼镜关机，按住 microSD 卡轻按弹出。
2. **插 Mac**：读卡器插到 Mac，点「重新检测」，选中出现的卷。
3. **写入**：点「写入文件」，在卡根目录创建 0 字节的 `ham_cfg_support`（无扩展名）。
4. **推出**：点「推出 SD 卡」，或 Finder 里推出后点「我已在 Finder 推出」。
5. **插回眼镜开机**：装卡、开机；文件会留在卡上，以后每次重启都会重新读取，FCC 保持开启。
   验证：主菜单 → **Transmission（图传）→ Pilot → Channel Mode → Manual**，FCC 下 40/60 MHz 应有 3 个频道。

如果第 3 步提示不可写，通常是 macOS 只读挂载：在「磁盘工具」里启用写入，或换一个读卡器。
- **注意**：社区反馈 `ham_cfg_support` 在 v01.00.1000 之后的部分固件可能失效。如果 1600 重启后仍回到 CE，说明文件没有被读取（不是文件被清除）；需要另找持久化入口或降级，这一步尚未完成。
- **不要放 `crackconfig`**：fw1600 的 `dji_sys` 会把 `crackconfig` 内容匹配到 EU 国家码表（AT..SI），强制 CE；FCC 用户请保持卡根目录没有该文件。App 的 FCC 向导/工具箱提供「移除 CE 覆盖（crackconfig）」。逆向细节见 [docs/FCC-REGION-RE.md](docs/FCC-REGION-RE.md)。
- **模拟模式（Mac 控制）**：写入眼镜的 `/data/local/tmp/odji/analog.cmd`，可切换 DIGITAL ↔ ANALOG、显示/隐藏 ODJI 菜单、调谐 BAND/CH/MHz、扫描频道。fw 1600 上自研 UI 进程运行在 `su` SELinux 域，读不到 `/dev/input`，所以实体 5D/BACK 暂时不能驱动 ODJI 菜单；这条 Mac 控制通路是当前可用的替代入口。
- **远程按键**：面板的 ↑↓←→/OK/BACK 和 `g3-analog --key up|down|left|right|enter|back` 会写
  `/data/local/tmp/odji/key.cmd`；`mod_analog_menu` 用与物理键相同的 `am_input()` 处理，实测
  `down -> 108`、`enter -> 28`、`BACK` 开合 ODJI 菜单。这样即使 su 域读不到事件设备，也能完整导航
  ODJI 菜单。原厂“图传/UAV 切换”列表的 vtable 探针结果见 [docs/STATUS-MENU-MAP.md](docs/STATUS-MENU-MAP.md)。

命令行等价：

```sh
recon/venv/bin/python tools/device/g3_device_tools.py --status
recon/venv/bin/python tools/device/g3_device_tools.py --gps off
recon/venv/bin/python tools/device/g3_device_tools.py --gps on
recon/venv/bin/python tools/device/g3_device_tools.py --fcc on
recon/venv/bin/python tools/device/g3_device_tools.py --fcc off

"$(swift build -c release --show-bin-path)/g3-analog" \
  --resources "dist/Goggles3 Toolkit.app/Contents/Resources/analog" --analog-on
```

> 模拟 SDR 载荷仍是**易失**的：断电后 Sparrow2 AP hook 复位。App 的「连接眼镜后自动安装」会在 USB 插入时自动重跑一键安装（默认关闭，可在面板打开）。真正“眼镜单独开机也自动”需要把 bringup 放进开机流程或改 SDR 固件，属于下一阶段；当前不做，以免变砖。

## 模拟图传基带验证

`g3-iq-decode` 接收已调到目标频道的单路宽带 FM 基带采样。输入是交错排列的有符号 8 位 I/Q，支持 10–32 MS/s，命令参数以 Hz 为单位。解码器通过相邻 I/Q 样本的相位差做 FM 鉴频，利用行同步跟踪行周期，通过场同步定位图像。叠在 CVBS 上的 OSD 随图像一起恢复。[ITU-R BT.470 模拟电视规范](https://www.itu.int/rec/R-REC-BT.470)

```sh
swift build -c release --product g3-iq-decode
"$(swift build -c release --show-bin-path)/g3-iq-decode" pal 20000000 < capture.cs8 > preview.y4m
ffmpeg -i preview.y4m -pix_fmt yuv420p preview.mp4
```

可选择 `pal` 或 `ntsc`。如果采样的 FM 极性相反，在采样率后加 `--invert`。输出为 1920×1080 灰度 YUV4MPEG2，保留居中的 4:3 图像。每场重采样为一帧，PAL 输出 50 帧/秒，NTSC 输出约 59.94 帧/秒。已用包含 OSD 标记的合成 I/Q 验证两种制式。

实录校验使用了一段中心频率为 5925 MHz、长度为 50 ms 的 NTSC 样本。将复数 Float32 I/Q 等比例量化为有符号 8 位后，按原始 10 MS/s 解码。鉴频结果与复数乘积参考一致，恢复了约 15.7346 kHz 的行同步并输出两个完整灰度场。[PySDR 实录和采样参数](https://www.pysdr.org/content/fpv_video)

G3 的认证测试列出了 5.8 GHz SDR 和 20 MHz 带宽。眼镜端仍需验证连续 I/Q 采集入口，以及能把新增帧交给显示和 USB 分享编码器的接口。当前工具在 Mac 上处理已有的 I/Q 采样。[Goggles 3 射频认证测试报告](https://fcc.report/FCC-ID/ss3tkgs323/7183119.pdf#page=9)

USB 接口与私有批量通道的实测枚举、自发数据包分析和阻塞结论见 [docs/RECON-USB.md](docs/RECON-USB.md)。

Visor Companion 公开安装包的逆向分析（DUSS 通道原语、眼镜端 shell 路径、插件 bundle 边界）见 [docs/RECON-COMPANION.md](docs/RECON-COMPANION.md)。

Assistant 2 固件模块的解包尝试、IM*H v2 容器结构与加密阻塞点见 [docs/RECON-FIRMWARE.md](docs/RECON-FIRMWARE.md)。

在 G3 本机直接选 Analog、搜台出画面的目标可行性评估、阻塞点与路线对比见 [docs/FEASIBILITY-ANALOG-GOAL.md](docs/FEASIBILITY-ANALOG-GOAL.md)。

## 构建

使用提供 Swift 6 的 Xcode 命令行工具。

```sh
swift test
bash scripts/build-app.sh
```

生成的 App 按当前 Mac 的架构编译和本机签名。构建脚本会下载并校验 FFmpeg 源码，编译 H.264 解码组件，再随 App 打包对应源码与许可证。运行 App 时可直接使用其内置解码组件。

USB 视频传输改编自 MIT 许可的 Goggle 3 LiveView，保留其[许可证](ThirdParty/Goggle3LiveView.LICENSE)。[上游源码](https://github.com/knpuma/goggle-3-liveview/tree/3edac3b5a3c1099a8cbe2e0dea180dcac33381a8)

视频解码由独立进程 FFmpeg 提供，按 LGPL 2.1 或更新版本编译和分发。[FFmpeg 源码发布页](https://ffmpeg.org/download.html)

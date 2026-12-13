# Analog RX 插件载荷（vendored）

本目录是 **Analog RX** 插件的设备端载荷（Windows 版由商店分发），从官方 Windows 安装器
`FIVAHelper.exe`（PyInstaller 单文件）内提取，供 Goggles3 Toolkit.app 在 Mac 上
把同一套插件装进 DJI Goggles 3。

| 项目 | 值 |
|---|---|
| 来源 | `https://fivasystem.top/`（市场页 `#/market`） |
| 宿主安装器 | `FIVAHelper.exe` |
| 宿主 SHA-256 | `3ccddb00bc987cd8deb921bf6b9e7df60f8da9ce190b68bac5df0288618c6ddd`（45 367 738 字节） |
| 插件 | Analog RX（`analog-rx`），beta / 免费 |
| 组件版本 | pluginloader-core `0.3.239`、analog-video `0.3.119`、goggles-ui `0.3.192`、bulk `0.2.22`、log-tcp `0.1.11`、standard `0.3.239` |
| 提取自 | `engine/G3-Analog-Installer/payload/` 与 `engine/G3-Analog-Installer/scripts/device_install.sh` |
| 目标固件 | G3 / `e3t_zv902` / `ro.build.version.incremental=38460`（01.00.1600） |
| 提取时间 | 2026-12-12 |

## 目录

```
payload/ipk/            opkg 安装包（core → standard 组 → analog-video）
payload/opkg            aarch64 opkg 二进制（在眼镜上运行）
payload/opkg.conf       opkg 配置（状态/缓存/锁路径指向 /blackbox/system/visor）
payload/originals/      原厂 dji_glasses / dji_upgrade（留作 /blackbox 运行时的 originals）
payload/vendor/         /vendor 开机钩子：default.prop、libvisor-boot-prep、libvisor-gui-boot、visor-gui.json
payload/vendor/lib64/visor-default.prop.stock   原厂 210 字节 default.prop（恢复用，sha 4f9f2793…）
scripts/device_install.sh                       设备端安装脚本（opkg 装包 + 钩子 + 启用标记）
scripts/install_visor_hooks_noreboot.sh          只写 /vendor 钩子、不重启的备用脚本（参考用）
scripts/restore_runtime.sh                       helper 自带的运行时恢复脚本（参考用）
scripts/rollback_visor_hooks.sh                  紧急回滚 /vendor 钩子（参考用）
scripts/visor_manual_start.sh                    手动拉起 visor 运行时（参考用）
manifest.sha256                                  载荷完整性清单（本目录内相对路径）
```

## 安装时对眼镜的改动（可逆）

- `/blackbox/system/visor/`：新建运行时树（opkg 安装、启用标记 `var/state/enabled/*`、`run/preload` 计划）；
- `/vendor/default.prop`：追加 `ro.boot.json=/vendor/lib64/visor-gui.json`（开机注入 visor GUI）；
- `/vendor/lib64/`：新增 4 个 visor 钩子文件；
- `/data/local/tmp/g3ai/`：安装暂存（含原厂 default.prop 备份）。

不改 `/system`、不做 dd、不刷固件。恢复原厂见 `docs/ANALOG-RX-PLUGIN-SPEC.md` 与 App 的
「恢复原厂（卸 visor 钩子 / 彻底恢复）」按钮。

## 许可与归属

- Analog RX 插件（含这里的载荷）是**本仓库作者与协作者的自研产品**：Visor 运行时由
  合作开发者（Visor 作者）提供/共同开发，用户为共同开发者（2026-12-12 确认）。
- 载荷随 `Goggles3 Toolkit.app` 分发属于自研产品的一部分；分发时必须保留本 NOTICE
  与 `manifest.sha256`。
- `payload/originals/` 为原厂 DJI 二进制的副本（`dji_glasses` / `dji_upgrade`），仅用于
  设备端 `/blackbox/system/visor/var/originals/` 的运行时恢复，不在 Mac 上执行。
- `payload/vendor/lib64/visor-default.prop.stock` 是原厂 `/vendor/default.prop` 的
  210 字节副本（sha256 `4f9f2793…`），恢复流程用它做原子替换前的哈希基准。

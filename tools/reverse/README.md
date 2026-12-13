# 逆向工具与流程（下一位开发者/下一次会话从这里开始）

这个目录放**可复用的逆向/解包工具**，以及我们从 FIVAHelper 这次任务里总结出的
操作流程。目标是：下次遇到同类「Analog RX 插件 / Windows 安装器 / 设备端 ipk」时，
不用再从零手搓脚本、也不会重复踩同样的坑。

配套的深度文档：

- [docs/ANALOG-RX-PLUGIN-SPEC.md](../../docs/ANALOG-RX-PLUGIN-SPEC.md) —— 从 FIVAHelper.exe 逆向出的
  Analog RX 插件安装/恢复/控制规格（命令级、含证据位置）。
- [docs/RETRO-ANALOG-RX-VS-DIY.md](../../docs/RETRO-ANALOG-RX-VS-DIY.md) —— 与自研路线的架构对比、
  学习点、操作流程反思和下次的改进清单。

## 工具

### `pyinstaller_extract.py`

解包 PyInstaller one-file 可执行文件（PE/ELF 都行），按原始相对路径还原内部文件树。
它自己解析 CArchive（cookie/ TOC / zlib），不依赖第三方包，支持 Python 3.12 产物。

```sh
python3 tools/reverse/pyinstaller_extract.py ~/Downloads/FIVAHelper.exe -o /tmp/plugin-helper
python3 tools/reverse/pyinstaller_extract.py <exe> -o <dir> --list     # 只看 TOC
python3 tools/reverse/pyinstaller_extract.py <exe> -o <dir> --allow-unknown
```

- 默认要求样本 SHA256 在脚本的 `KNOWN_SHA256` 表里（FIVAHelper.exe 已登记），
  陌生样本会被拒绝——避免不小心把来源不明的东西解到共享目录。
- 输出 `<out>/_archive.json`（每个条目的路径/大小/是否压缩/vs Python 版本），
  以后写报告可以直接引用。
- **经验**：先读解出来的 `engine/**/*.py`（编排层）和 `scripts/*.sh`（设备端），
  最后才看二进制；这次 90% 的安装逻辑都在 Python/Shell 里，反汇编只需要补充细节。

### `ipk_extract.py`

解包 opkg 的 Debian 格式 `.ipk`（ar + control.tar.gz + data.tar.gz）。

```sh
python3 tools/reverse/ipk_extract.py ThirdParty/AnalogRX-Plugin/payload/ipk/*.ipk -o /tmp/ipk
python3 tools/reverse/ipk_extract.py <one.ipk> --meta     # 只看 control 字段
python3 tools/reverse/ipk_extract.py <one.ipk> --list     # 解包 + 只报文件数
```

- **为什么要自己写**：macOS 的 `/usr/bin/ar`（LLVM）处理不了这些 ipk 的成员名
  （名字带尾 `/`，会被当成目录，`ar x` 静默失败且不报错）。第一次解包时踩过这个坑。
- 自动拒绝绝对路径和 `..`，symlink 也按普通文件写回，避免污染共享目录。
- **经验**：`.ipk` 的 `control`/`Depends` 就是组件边界与版本关系；
  `share/**/plugin.json`、`runtime.plan`、`runtime-<build>.admit`、`etc/security.conf`
  这些**声明式文件**往往比反汇编更快告诉你系统怎么工作。

## 下次的推荐流程（按顺序）

1. **先拿「宿主安装器」**：Windows 单文件安装器/桌面助手通常包含完整编排层、
   设备端脚本和载荷；比直接逆向设备快一个数量级。
2. **工件清单化**：解包后先列文件树 + SHA256 + 版本号（`ipk control`、`plugin.json`），
   写进 `manifest.sha256`，后面所有结论都引用它。
3. **读声明式配置**：manifest / plan / admit / security.conf / schema JSON 先过一遍；
   它们定义目标设备、固件准入、依赖、命令列表和权限位。
4. **利用对方的自描述接口**（如果设备在线）：
   - `/blackbox/system/visor/bin/pluginloaderctl list` —— 列出全部命令；
   - `pluginloaderctl invoke <id> <params-json>` —— 直接问状态；
   - 设备端 `log-tcp` 模块 / `diagnostics.export` —— 流式日志、导出诊断；
   - `visor-device-access status` —— 看 USB 组合与 ADB 授权状态。
   **先连上再逆向**，能省大量 strings 猜测。
5. **再反汇编**：`strings` 找路径/环境变量/错误文案 → 推断状态机与边界条件 →
   用 `llvm-objdump`/Ghidra 做定点确认。结论按「反汇编确认 / 字符串推断 / 未验证」标注。
6. **动态验证**：优先用合成输入/回放（我们已有 `verify_analog_display.py` 的彩色条、
   `g3-iq-decode` 的离线 I/Q 样本），不要一上来就在真机上跑未验证的写操作。
7. **落三件套**：命令级 spec、可复用工具、幂等回归脚本（install / status / restore / verify）。

## 安全与设备纪律（来自事故复盘）

- **同一时间只允许一个会话/脚本占用眼镜**（历史上的并行会话互相改 SELinux/重启 UI）；
  建议开工前写一个 `device-lease` 标记，结束再删。
- **危险写操作统一入口**：固件/设备准入 → 读目标值校验（哈希/内核字/build）
  → 备份 → 原子替换 → 回读验证 → 失败回滚。不要写「硬编码地址 + 盲写」。
- **一次只变一个变量**，每步留证据（截图/日志/状态快照），失败先断电重启（易失方案）。
- 不在原厂 UI 进程里做堆扫描、fork 自测、长时间阻塞的 remote call（历史上三次 adb offline
  都是这么来的）。
- 每次开工先记录基线：`build`、`getenforce`、进程、挂载、`/vendor` 哈希；
  收工更新 `docs/STATUS.md`。

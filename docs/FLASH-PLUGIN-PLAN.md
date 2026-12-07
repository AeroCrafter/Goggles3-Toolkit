# 把模拟接收"刷"进 G3（持久插件）方案 — 2026-12-07 夜

## 为什么必须走"刷入"

现状（已实测）：

- 原厂 UI 由 init 启动（`/system/etc/init/dji_glasses.rc`，`property:dji.glasses_service=1` 触发）。
- 手动 `setsid` 拉起第二个 `dji_glasses`：进程能跑，EW vtable 也能 patch，但**显示/DSP 初始化不完整**
  （`ss_dsp_framework_init`、`duss_event_create_client failed`），叠加和菜单都不可见。
- `/system` 是 dm-verity 只读分区，直接替换二进制/rc 会被拒绝。

因此要实现「原厂界面里多一个 ANALOG」「点画面能控制」「投屏+调试共存」，需要一次**系统级刷入**：
关闭 verity → 在 init 的 dji_glasses 服务里注入 `LD_PRELOAD` 加载我们的 mod → 原厂 UI 进程内运行
`menu-inject` / `analog-switch` / `sdr-view` / `analog-menu`，同时可选起 `s2_sdr_daemon`。

## 刷入后的架构

```
init -> dji_glasses (原厂 UI, u:r:su:s0)
          + LD_PRELOAD=/system/odji/libodji_loader.so       <- rc 里 setenv
          + ODJI_MODS_DIR=/system/odji/mods
          -> mod_analog_switch: 原厂「状态→切换→选择机型」列表追加 ANALOG 行
          -> mod_sdr_view:      模拟画面/频谱叠加（stride 8192 修正后）
          -> mod_analog_menu:   现有 ODJI 菜单（BACK 长按）
          -> mod_input_guard / key bridge: 按键注入
/system/odji/
          libodji_loader.so, mod_*.so, s2_sdr_daemon, s2_usb3_ctl, die_probe, ...
/data/local/tmp/odji/  (运行时状态/日志，和现在一样)
```

PC 控制通道（替代物理按键 / 点画面操控）：

1. **ADB 通道（先跑通）**：`adb shell input`/key 注入 + 我们 mod 的 `/data/local/tmp/odji/key.cmd`
   桥；App 预览上两个虚拟键 BACK / OK + 点击坐标 → 事件。需要 ADB 模式（投屏会断）。
2. **RNDIS UDP 通道（最终）**：mod 在眼镜上监听 UDP（192.168.60.2:PORT），PC 侧用我们的
   RNDIS userspace 栈（G3USBReceiver 已有 ARP/IPv4/UDP 实现）发送控制包 →
   **投屏和控制可以同时**，不需要 ADB。协议自定义、加密无必要（USB 直连）。

## 刷入步骤（Mac 侧运行）

```sh
# 0) 先进入 ADB 模式（App「一键安装模拟接收」的前半段 / 或 DUML 扫描）
# 1) 关闭 verity（会要求重启）
tools/flash/install_plugin.sh --disable-verity
# 2) 眼镜断电重启 -> 重新开 ADB -> 再跑
tools/flash/install_plugin.sh
# 3) 再重启一次 -> 原厂 UI 自动带我们的 mod 启动
tools/flash/install_plugin.sh --verify
```

回滚：

```sh
tools/flash/uninstall_plugin.sh   # 恢复 dji_glasses.rc.orig，删除 /system/odji
```

## 风险与保护

- 已做 **19 个分区双重校验备份**（`~/goggles-backup/`，含 system/system_2/vendor/vendor_2）。
  任何系统改动都可恢复。
- 只改 `/system/etc/init/dji_glasses.rc`（加 4 行 setenv）和新增 `/system/odji/` 目录；
  不替换原厂二进制、不改属性/校准分区。
- 若 UI 起不来：`adb shell setprop dji.glasses_service 0/1` 或恢复 rc.orig 后重启；
  最坏用备份写回 system 分区。

## 等待用户确认

刷入需要关闭 dm-verity（设备状态改变，可恢复）。用户同意后执行。


## 2026-12-07 深夜：路线修正（/system 刷入被 bootloader 堵死 → natartos 式注入）

实测：
- `adb disable-verity` 在本机 bootloader 上**不生效**：重启后 `ro.boot.veritymode` 仍是
  `enforcing`，`/system` 依旧只读（没有标准 vbmeta，`adb remount` 失败）。
- 直接 ptrace attach 原厂 UI 在 enforcing 下被 SELinux 拒绝（rc=-13）。

开源参考 [shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link)
（AGPL-3.0，G3 fw 01.00.1400 实测 ~100fps）的注入方式其实是：

1. **用 /dev/mem 把内核 `selinux_state.enforcing` 写 0**（临时 permissive，重启即恢复）；
2. `mount -o rw,remount /vendor`（vendor 是普通 ext4，不是 dm-verity）；把
   loader/mods 放到 `/vendor/natartos/`（我们放 `/data/local/tmp/odji` 也一样）；
3. **停 init 服务 → 用 shell 循环带 LD_PRELOAD 重启 dji_glasses**（`inject.sh`），mods 跑在
   正常初始化的 UI 进程里；
4. permissive 下这个手动启动的 UI 显示/ DSP 初始化正常（enforcing 下会失败）。
5. 画面叠加用 `fb_shared` 共享内存 + overlay hook（natartos 的方案）。

我们对应的实现：
- `tools/device/selinux_permissive.py`：扫描 /dev/mem 找 fw1600 的 selinux_state
  （结构匹配：enforcing 字节 + policycap + 两个内核指针），确认唯一候选后写 0，
  并校验 readback/getenforce；`--restore` 恢复。
- `tools/device/odji_inject.sh`：停服务 + LD_PRELOAD respawn 原厂 `dji_glasses`
  （崩溃 5 次放弃），日志 `odji_inject.log`。
- 验证界面：`mod_display_hook` 的 `capture-on` 会把手上的 display 帧 dump 到
  `/data/local/tmp/odji/capture.argb`，可以直接 adb pull 到 Mac 看眼镜画面
  （不依赖 OTG 投屏）。

这套不写 /system、不改分区；permissive 写内核内存有风险但**断电重启即完全恢复**。


## 2026-12-08 00:00：ptrace 运行时注入打通（关键突破）

permissive 之后 `PTRACE_SEIZE/INTERRUPT/GETREGSET` 可用（enforcing 下 attach 被拒）。
新增 `tools/device/g3inject.c`（freestanding aarch64）：

- 找到目标进程 libc/libdl 基址 → `PTRACE_SEIZE` + `INTERRUPT` 停住线程；
- 远程调用 libc `mmap()` 分配 RW 页，`PTRACE_POKEDATA` 写入 .so 路径；
- 远程调用 libdl `dlopen(path, RTLD_NOW)` → loader 在**原厂 UI 进程内**运行。

实测（stock dji_glasses pid 20753）：7 个 mod 全部加载，`analog-switch` hooks 安装成功
（auto object count=10），且原厂 UI 保持 4 个 /dev/input fd（输入正常）。
这解决了"手动重启的 UI 收不到按键/渲染不完整"的根本问题；后续 mod 直接注入运行中的原厂 UI。

辅助模式：`--call PID FN a0..a5`（远程调用函数）、`--dump`、`--sym PID NAME`
（远程 dlsym，用于拿 vtable/函数运行时地址）；loader 默认 mods 目录改为
`/data/local/tmp/odji/mods`。


## 2026-12-08 00:15：运行中注入 + 自测工具链（未完成验证）

进一步事实（fw1600，libew_gls.so 从设备拉取的文件与运行镜像有约 -0x218000 的 vaddr 偏移，
所以一律用运行时 `dlsym` 地址，不要用文件 vaddr）：

- `__vmt_<Class>` 导出的“描述符”在运行时就是**类 vtable 表**：例如
  `__vmt_DuStatusMenuUavSwitchItemMenuDataSource` 的 +0x58 处是 `_Size`、+0x60 处是 `_At`
  （与之前通过文件反汇编得到的 11/12 槽一致）。
- `EwGuiGetRootObject(void* slot)` 读取 slot 指向的 root 指针；**目前没找到正确的 slot**
  （`ew_handle` 猜错，返回的是函数指针，DriveKeyboardHitting 不可用）。
- `PTRACE_PEEKDATA` 在本机内核上返回 -14(EFAULT)（POKEDATA 可用），改用
  `process_vm_readv` 读目标内存（`g3inject --read/--dump`）。
- `g3inject` 注入器（SEIZE/INTERRUPT/GETREGSET + 远程 mmap/POKEDATA/dlopen）已稳定：
  原厂 UI 进程内加载 mods、保持 4 个 /dev/input fd，注入后 UI 可继续正常操作。
- 给 stock UI 注入时**必须只加载安全 mod 集合**：`mod_reverse_view.so` 在注入场景会崩溃
  （tombstone: rv_worker+516 SEGV_ACCERR），`mod_sdr_view`/`mod_analog_menu` 依赖启动期环境，
  也会让 UI 不稳定；ANALOG 行验证只加载 `mod_analog_switch.so`（+ 只读探针 `mod_probe.so`）。
- 已加 `mod_probe`：inline-hook 状态菜单/切换菜单/PlayerRadioGroup 的 Size、At 做**只读观测**，
  用于在没有画面回传时从日志判断按键导航到哪一层。
- 新增 `tools/device/keydrive.py`（远程调用 CoreRoot_DriveKeyboardHitting 试按键，
  root 尚未拿对，暂不可用）、`tools/device/find_ds.py`（扫描 ds 实例并远程触发 At(count)，
  受 adb 读内存速度/稳定性限制，尚未跑通）。
- 共同工作区有另一个会话在同时改眼镜和仓库（SELinux 会被对方改回 enforcing、UI 会被重启），
  做设备实验前要重新跑 `tools/device/selinux_permissive.py` 并检查 pid 是否稳定。

下一步（设备重新上电后）：
1. `selinux_permissive.py`；重启 UI 到稳定 pid；`g3inject` 注入 loader（只放 analog-switch）。
2. 用户按实体键打开 状态→切换→选择机型；确认 `analog-switch.log` 出现 `Size() live_count=10 -> 11`
   和 `At(10): ...`（= ANALOG 行被列表请求）。
3. 若 At(10) 里模板 item 与 index0 是同一个对象，改用 `At(ds,12)` 取独立 item 再改标题。
4. 之后接命中回调（选中 ANALOG 行时写 `source analog`）和画面显示通路。

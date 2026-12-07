# 设备卡死/恢复手册（2026-12-08 事故后整理）

## 今天踩到的两次"必须物理重启"的坑

### 1. kill 掉 `dji_glasses` → 看门狗整机重启
原厂 UI 进程有看门狗（或 init 服务联动）。`kill -9 dji_glasses` 会导致**眼镜整机重启**，
表现为 USB 断开再枚举、adb 消失。以后**严禁 kill UI**：
- 要重新加载 mod：往 UI 里注入一个**新的 loader 副本**（不同文件名，如
  `libodji_loader_<epoch>.so`），`dlopen` 不同路径会作为新实例执行构造函数，不需要重启 UI；
- 确需重启 UI 时接受它会重启整机。

### 2. 注入时远程 `dlopen` 阻塞 → UI 主线程被 ptrace 停住 → adbd 卡死（本次事故）
往运行中的 UI 注入时，如果 loader 构造函数阻塞（例如在 mod 里 fork 后子进程继承
锁/管道导致卡住），`g3inject` 的 remote call 不返回，目标主线程一直停着，最终 adbd 挂掉，
**只能断电重启**。
已修复（`tools/device/g3inject.c`）：
- remote call 现在有 5 秒超时；超时后 `PTRACE_INTERRUPT` + 恢复寄存器 + detach，
  不会把目标永久停住。
- 仍建议：**不要往运行中的 UI 注入会 fork/阻塞的 mod**（如 `mod_findds` 的 fork 自测）；
  这类自测只在专用测试进程里做。

## 典型故障 → 处理

| 现象 | 能否远程恢复 | 处理 |
|---|---|---|
| `adb devices` 显示 `offline`，USB 仍在、接口是 `acm,adb` | 基本不能（本次试过 USB reset / set_configuration / 原始 ADB 握手 / ACM 串口 DUML，全部无效） | **长按电源键关机再开机**；设备数据/分区无损 |
| USB 完全消失 | 不能 | 关机再开、换线/换口 |
| 设备出现在 stock 组合（8 接口），无 adb | 能 | `recon/venv/bin/python tools/analog/g3_analog_flash.py --duml-only` 重新开 ADB |
| daemon 报 `Sparrow2 AP hook ping failed` | 能 | 重新 `s2_ap_bringup.py`（不要 kill -9 daemon；用 `tools/device/odji_rf_stop.sh` 优雅停） |
| 屏幕残留模拟画面 | 能 | 重新注入 overlay 后跑一次 `analog-on` 画回原厂背景（installed scripts 里有），或断电重启 |

## 重启后一键恢复

```bash
# 1. 上电、插 USB、关掉 DJI Assistant 2
# 2. 若 adb 不在：
recon/venv/bin/python tools/analog/g3_analog_flash.py --duml-only
# 3. 一条命令恢复全部（permissive + bringup + daemon + 注入 + 显示）
python3 tools/analog/install_analog_display.py
# 4. 验证显示通路
python3 tools/device/verify_analog_display.py --png /tmp/verify.png
```

## 安全底线（永远不要做的事）
- 不写 `/system`、`/vendor`、boot 分区；permissive 只写内核 selinux_state（断电即恢复）；
- 不 `kill -9` `dji_glasses` / `s2_sdr_daemon`（除非接受重启/重建 bringup）；
- 注入 mod 先确认它不会在构造函数里阻塞；注入工具保持超时保护；
- 出问题先断电重启，设备会回到 100% 原厂（SDR hook 也是易失的）。

## 2026-12-08 02:47 第三次事故：UI 进程内扫描 /proc/self/mem 导致 adbd 卡死
- 为定位"列表数据源对象"，在 UI 进程里加了只读堆扫描 mod（`mod_dsscan`，用 pread
  扫所有 rw 匿名映射找 vtable 指针）。扫描开始后 **adb shell 无响应、USB 仍枚举**，
  之后变成 `adb offline`，无自动恢复 → 需要长按电源键重启。
- **教训：不要在大进程（UI）里做全堆 /proc/self/mem 扫描**，即使只读也会拖死系统；
  需要对象地址时用**本进程回调里顺手缓存**（例如 Size(ds) 参数）或 hook 时记录，
  禁止主动扫堆。
- 恢复步骤：长按电源键关机再开机 → 双击桌面「G3模拟图传安装器」→ 稳定插件集自动恢复。

## 后续计划：在"选择机型"菜单里加"模拟图传"（安全路线）
1. 不再扫堆：`mod_analog_switch` 的 Size(ds) hook 会把真实数据源对象指针缓存到
   `/data/local/tmp/odji/ds-ptr`（用户打开一次"选择机型"即可）；
2. 用 `tools/device/test_extra_row.py <pid>` 以真实 ds 调用 At(ds, 10)：
   插件用 `MxBindableMenuItemData_CreateCopy()` 深拷贝最后一行数据对象，并把标题
   字段（data+0x80）改为 "模拟图传"，返回给列表 → 列表自己创建第 11 行视图；
3. 用 `mod_actprobe`（只读日志钩子）记录用户点选 O4/O3 时触发的激活函数与参数，
   据此在 ANALOG 行被选中时改成"进入模拟模式"（而不是切换 UAV 类型）。

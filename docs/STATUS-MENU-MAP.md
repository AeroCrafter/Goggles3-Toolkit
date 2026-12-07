# G3 原厂「图传 / UAV 切换」菜单 vtable 地图（fw 01.00.1600 / build 38460）

探针：`ThirdParty/OpenDJI/mods/mods/analog-switch/analog_switch.c`（`mod_analog_switch.so`），
只在 `/data/local/tmp/odji/analog-switch-on` 存在时运行，只读、不 patch。

```sh
# 构建（NDK r27c）
CC=/tmp/android-ndk-r27c/toolchains/llvm/prebuilt/darwin-x86_64/bin/aarch64-linux-android28-clang
$CC -O2 -Wall -Wextra -fPIC -fvisibility=hidden -IThirdParty/OpenDJI/mods \
  -shared -o /tmp/mod_analog_switch.so \
  ThirdParty/OpenDJI/mods/mods/analog-switch/analog_switch.c
adb push /tmp/mod_analog_switch.so /data/local/tmp/odji/mods/
adb shell 'chmod 644 /data/local/tmp/odji/mods/mod_analog_switch.so; touch /data/local/tmp/odji/analog-switch-on'
# 重启注入 UI 后读日志
adb shell cat /data/local/tmp/odji/analog-switch.log
```

## 关键 vtable / slot（本次实测）

| vtable | 方法 | slot |
|---|---|---|
| `__vmt_DuStatusMenuUavSwitchItemMenuDataSource` | `__ReInit` | 9 |
| 同上 | **`Size`** | **11** |
| 同上 | **`At`** | **12** |
| 同上 | `DuStatusMenuUavSwitchRadioGroupMenuItem__Init` | 72 |
| `__vmt_DuStatusMenuUavSwitchItemProvider` | `Size` / `At` | 26 / 27 |
| `__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu` | `Size` / `At` | 11 / 12 |
| `__vmt_DuStatusMenuUavSwitchDataSource` | 继承 `StatusMenuDataSource_Size/At` | 23 / 24 |
| `__vmt_DuStatusMenuStatusMenuDataSource` | `Size` / `At` | 基础类 |

`DuStatusMenuUavSwitchItemMenuDataSource_Size()` 读一个全局 LUT 计数（最大 13，`At` 里
`cmp w20,#0xd; b.lo`）；`At()` 按 index 从数据源对象的固定字段（`x19+offset`）返回条目。
因此“加一行 Analog”不需要改 LUT，只要：

1. 在打开切换菜单时捕获 `Size(ds)` 的 `ds`（类 vtable 共享，第一次调用即可）；
2. `Size` 返回 `orig + 1`；
3. `At(ds, orig)` 返回一个克隆的 `DuStatusMenuUavSwitchRadioGroupMenuItem`（模板取
   `At(ds,0)`），把标题改成 `ANALOG`、动作改成写 `source analog` / `source digital`；
4. `At(ds, i<orig)` 继续走原函数。

`DuStatusMenuUavSwitchRadioGroupMenuItem` 是 radio-group 条目，克隆后需要确认它的
`onActivate`/`onSetValue` 字段布局；`mods/analog-switch` 的下一阶段（stage 2）会先只加行、
不改原条目，测到菜单里出现 ANALOG 再接触发逻辑。

## 当前阻塞

- 自研 UI 进程在 `u:r:su:s0`，读不到 `/dev/input`；实体 5D/BACK 进不了 ODJI。
  - 已加 **`/data/local/tmp/odji/key.cmd` 远程按键桥**：Mac 写 `up/down/left/right/enter/back`，
    `mod_analog_menu` 用与 evdev 相同的 `am_input()` 处理；已验证 `key.cmd down -> key 108`、
    `enter -> 28`、`BACK` 开合 overlay。
  - `tools/analog/g3key.c` 的 uinput 注入已修好（本内核需要先 `UI_DEV_SETUP` 再 `UI_DEV_CREATE`，
    见 `docs/ANALOG-FLASH.md`）；但自研 UI 不枚举新 uinput event 节点，stock UI 才可能。
- 要把 mod 注入 init 启动的 stock `dji_glasses`（`dji_services` 域），才能同时拿到
  `/dev/input` + stock 菜单；`wrap.dji_glasses` 被 SELinux 拒绝，`/system` 只读，仍是下一步。

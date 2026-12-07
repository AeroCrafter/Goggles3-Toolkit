# 模拟图传接入 G3 原厂 UI 的方案（用户需求）

## 需求（2026-12-07）

不另做 ODJI 独立菜单，而是**保留 G3 原来的操作方式**：在「选择图传」的界面里，在现有
`O4 Pro` / `O4` 等条目下面增加一个 **Analog** 条目；选中 Analog → 切到模拟接收并显示画面；
选回 O4 → 正常切回数字图传。即完全按原厂 UI 的交互习惯切换。

## 关键发现：原厂 UI 自带 AVIN（模拟视频输入）数据模型

从 `/system/lib64/libew_gls.so`（已拉到 `recon/gui/`，含 `.gnu_debugdata` 压缩符号表）里找到：

```
DeviceAVINAVINEnable            (get/set/push)     —— 模拟输入开关
DeviceAVINBrightnessLevel       (get/set/push)     —— 亮度
DeviceAVINSaturationLevel       (get/set/push)     —— 饱和度
DeviceAVIN::SetDataClass / ::AVIN / ::Brightness / ::Saturation
DEVICE_DeviceAVINAVINEnable_fields 等
```

说明原厂 UI 框架（EW/`libew_gls.so` + `DjiGuiMw` 数据总线）**本来就预留了 "AV IN"
（模拟视频输入）设备类型和设置项**，只是 G3 上没有对应的硬件/消息让它在界面上出现。
这比"外挂菜单"更接近用户要求的原生交互。

另外找到「图传」菜单相关类：

```
DuTransmissionMenuMenu                       —— 图传菜单主体
DuTransmissionMenuTransmissionModeSegmented  —— 图传模式分段控件
DuMenuItemsTransmissionMenuIndexDataSource   —— 图传菜单条目数据源
   onBroadcastChanged / updateBroadcastDataName
```

以及通用列表控件 `DuThemedControlsVerticalListMenu` / `SelectorList` / `ListItemProvider`。

## 两条可行路线

### 路线 A（优先）：让原厂 UI 原生出现 Analog/AV IN 源

1. 确认「选图传」页到底是 `DuTransmissionMenu*` 还是主菜单的设备列表（需要用户提供该界面照片，
   或修好 UI 截图后逐屏定位）。
2. 找到该列表的数据源对象/`Size`/`At`/选中回调的 vtable（menu-inject 已有的 EW vtable
   patch 技术可直接复用；当前工作区版本已能让侧边栏 ODJI 行在 fw1600 生效）。
3. 在该数据源里追加一个 "Analog" 条目，选中时写命令文件：
   - `echo "source analog" >> /data/local/tmp/odji/analog.cmd`（需给 daemon 增加 auto 模式：
     自动搜台→锁定最佳频道→进入模拟解调）；
   - 选回 O4 时写 `echo "set-mode digital" >> analog.cmd`，daemon 调 `CMD_RESTORE_DIGITAL`
     把射频前端交还原厂，同时 `sdr-view` 撤掉模拟画面叠加。
4. 显示：Analog 选中时由 `mod_sdr_view.so` 把解码画面全屏叠加（现有机制），O4 时撤掉叠加、
   显示原厂数字画面。

### 路线 B（兜底）：在主菜单加 ODJI 行

当前工作区里已有（另一并行改动）：`menu-inject` 用导出符号 `__vmt_DuThemedControlsMainMenu`
在 fw1600 上 patch 成功。可作为路线 A 完成前的入口。

## 待确认（需要用户）

1. 「选图传」界面具体是哪一屏：主菜单里的「图传」，还是连接设备列表/首页设备卡片？
   最好给一张眼镜屏照片。
2. O4 Pro / O4 条目是同一列表的不同设备，还是两个层级？
3. 选中 Analog 后是否需要自动搜台锁定，还是沿用当前选中频率。

## 现状与风险

- 眼镜 UI 是 init 服务（`/system/etc/init/dji_glasses.rc`，`disabled`，由
  `property:dji.glasses_service=1/0` start/stop）。手动 `setsid` 注入的 UI 进程在部分情况下
  不推帧（`display-hook` pushes≈0），所以改 UI 后必须用 `frames`/截图验证渲染健康；
  App 安装流程已带自动回滚。
- 当前有另一会话在同时重启/修改眼镜 UI（FCC/GPS、menu-inject），调试时注意串行，避免
  两个 agent 同时注入导致渲染状态互相覆盖。


## 在 fw 1600 上实测到的 EW vtable 布局（探测 mod 结果）

探测 mod：`ThirdParty/OpenDJI/mods/mods/analog-switch/analog_switch.c`
（flag `/data/local/tmp/odji/analog-switch-on`，只读探测、不 patch）。
日志样例：`docs/evidence/ui-probe/analog-switch.log`。

注意：设备**运行时加载的 libew_gls.so** 与我们从 `/system/lib64` 拉下来的文件在符号
地址上相差固定 `+0x2D50000`（同一构建的不同段布局/加载视图），所以下表的运行时地址都
是"运行时指针 - libew_base"再减 bias 后映射到 `nm` 符号得到的。

| 类 vtable | 关键 slot |
|---|---|
| `__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu` | [11] Size、[12] At、[8] `_Init`；[47]/[48] 是 `AudienceRadioGroupMenu_Size/At`（另一条继承链） |
| `__vmt_DuStatusMenuUavSwitchDataSource` | StatusMenuDataSource 基类链：[20] Init、[21] ReInit、[22] Done、**[23] Size、[24] At**；本类方法 `onCommit`/`onPopUpUavSwitchMenu`/`OnGetToSetUavType`/`OnSetToSetUavType`/`getIndexOfUAVTypeInLUT`/`ConfigLUT`/`DismissCurrentMenu` 均为导出符号 |
| `__vmt_DuStatusMenuUavSwitchIndexedImageMenuItem` | 菜单项类：[8] Init、[54] `OnSetCaption`、[55] `onEnableOutlet`、[56] `InitializeWithData`、[57] `Menu`、[58] `OnSetOnActivate` |
| `__vmt_DuStatusMenuUavSwitchButton` | [8] Init、[56] `InitializeWithData`、[58] `OnSetOnActivate`、`activateAction` 导出（quick bar 上的"切换无人机"按钮） |

### 下一步实现（mod_analog_switch v0.2）

1. 在 `__vmt_DuStatusMenuUavSwitchDataSource` 的 [23] Size / [24] At 上做 class-vtable patch
   （参考菜单注入的 wrap 方式）：
   - `wrap_size(ds)` = 原始 Size + 1；
   - `wrap_at(ds, i)`：`i < orig_size` 走原始 At；`i == orig_size` 返回我们克隆的
     `DuStatusMenuUavSwitchIndexedImageMenuItem`（复制 `orig_at(ds,0)`，用
     `EwNewStringAnsi("ANALOG")` 改标题），它的 OnActivate 调我们的函数；
   - 我们的函数把 `source analog` 写进 `/data/local/tmp/odji/analog.cmd`（守护进程消费）。
2. 切回数字：inline-hook `DuStatusMenuUavSwitchDataSource_onCommit`（导出符号，入口
   16 字节绝对跳转 + trampoline，参考 input-guard 的技术），在真正 commit 之前写
   `source digital`，然后继续原函数 → 用户选回 O4/O4 Pro 时自动恢复。
3. 在眼镜 "设置/状态菜单 → 切换无人机" 列表里验证：应出现 ANALOG 行；选中出模拟画面
   （无 VTX 时是频谱/雪花），选回 O4 恢复数字。


## mod_analog_switch v0.2 — "ANALOG" 行实现（2026-12-07）

文件：`ThirdParty/OpenDJI/mods/mods/analog-switch/analog_switch.c`（flag 开启：
`touch /data/local/tmp/odji/analog-switch-on`；否则只写一行 disabled 日志，不 patch）。

实现（复用 menu-inject 的 vtable patch 手法）：

1. 解析 `__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu`（这是"选择无人机/图传"列表的数据源，
   其 [11]=Size、[12]=At 已由探测 mod 在 fw1600 上确认）。
2. mprotect 后把 [11]/[12] 换成 `wrap_size`/`wrap_at`：
   - `wrap_size(ds)`：首次调用时记录实例并准备 item，返回原 Size+1；
   - `wrap_at(ds, i)`：`i < 原Size` 走原函数；`i == 原Size` 返回克隆的 "ANALOG" 菜单项。
3. item 克隆自列表第一行（template），沿用 menu-inject 的 256 字节布局：
   `[4]` action 对象、`[5]` action 方法、`[16]` 标题、`[17]` 副标题；
   标题用 `EwNewStringAnsi("ANALOG")`，副标题 "FPV"。
4. 选中 ANALOG → 我们的 action 追加 `source analog` 到 `analog.cmd` →
   daemon 扫台（逐个验证 CVBS）→ 锁频 → sdr-view 叠加模拟画面。
5. 日志：`/data/local/tmp/odji/analog-switch.log`（vtable patch、每次 Size/At 调用、
   item 返回、action 触发）。

待验证（需要人在眼镜前点开"切换无人机"菜单）：
- ANALOG 行是否出现在 O4 Pro/O4 列表下；
- 选中后是否切到模拟画面；
- 选回 O4 时是否恢复数字图传（后续在 `DuStatusMenuUavSwitchDataSource_onCommit`
  上 inline hook 写 `source digital`，v0.3 做）。


## v0.4 — 对准用户实际打开的界面（2026-12-07 晚）

用户确认：ANALOG 想出现的位置是 **「状态」→「切换」→「选择机型」**。该列表的数据源是
`DuStatusMenuUavSwitchDataSource`（它继承了 `DuStatusMenuStatusMenuDataSource` 的
Size/At 接口，在类 vtable 的 **slot[23]=Size、slot[24]=At**，已由探测 mod 确认）。

因此 v0.4 同时 patch 两个类 vtable：

| 目标 | vtable 符号 | Size/At slot |
|---|---|---|
| 播放器/无人机 radio-group 列表 | `__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu` | 11 / 12 |
| **「状态→切换→选择机型」列表** | `__vmt_DuStatusMenuUavSwitchDataSource` | **23 / 24** |

两个目标各自维护克隆的 ANALOG item + action；选中 ANALOG 仍写 `source analog`，
克隆的"真实机型"行的 action 会先写 `source digital` 再调用原厂 action（切回数字图传）。

**渲染前提（重要）**：手动 `setsid` 启动的第二个 dji_glasses 在本机 fw1600 上
DSP/display 初始化失败（`ss_dsp_framework_init` / `duss_event_create_client failed`，
无 1920×1080 显示 surface），因此 overlay 不可见、原厂列表也不会显示我们的行。
下一步需要把 mod 注入 **init 启动的原厂 UI 进程**（ptrace/frida 动态注入，或
disable-verity 后在 init rc 里加 LD_PRELOAD 包装），而不是替换 UI 进程。

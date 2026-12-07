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

# Goggles3 Toolkit

在 Mac 上通过 USB 观看、全屏显示和录制 DJI Goggles 3 的实时画面。App 会识别设备，在停播或断开时释放 USB。视频在本机解码。当前支持一副眼镜，Mac 需要运行 macOS 14 或更新版本。

## 投屏

1. 打开 `dist/Goggles3 Toolkit.app`，用 USB 数据线连接已开机的 Goggles 3。如果 DJI Assistant 2 正占用 USB，在它空闲时退出。
2. 在眼镜里进入 **设置 → 关于 → OTG 有线连接**，从快捷菜单开启 **通过 Wi-Fi 分享图传画面至移动设备**。该开关也启用 App 使用的 USB 视频通路。
3. 点击 **开始投屏**。没有连接飞行器时，可在 **设置 → 相机 → 高级相机设置** 开启 **实景画面录制**，分享眼镜画面。

点击 **全屏** 只显示画面和退出控件，可按 Esc 退出。

## 录制

先点 **选择保存文件夹**。App 会记住该位置。在投屏时点 **开始录制**，然后点 **停止录制**，即可把收到的画面保存为无声的 H.264 MP4。拔线或停止投屏也会结束录制并保存已收到的画面。可点 **在访达中显示最近录制** 找到文件。

## 眼镜端播放与固件

本版通过 USB 接收。DJI 官方的无线分享功能将眼镜画面发给手机端 DJI Fly。DJI 的公开接口未提供把 Mac 桌面实时送入 G3、用眼镜控制 Mac 或通过蓝牙传视频的入口。眼镜可通过 microSD 播放 H.264 或 H.265 编码的 MP4 和 MOV。[DJI Goggles 3 常见问题](https://www.dji.com/goggles-3/faq)

原厂固件不支持模拟接收。App 提供打开 DJI Assistant 2 的官方固件管理入口。[DJI Goggles 3 下载中心](https://www.dji.com/goggles-3/downloads)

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

## 构建

使用提供 Swift 6 的 Xcode 命令行工具。

```sh
swift test
bash scripts/build-app.sh
```

生成的 App 按当前 Mac 的架构编译和本机签名。构建脚本会下载并校验 FFmpeg 源码，编译 H.264 解码组件，再随 App 打包对应源码与许可证。运行 App 时可直接使用其内置解码组件。

USB 视频传输改编自 MIT 许可的 Goggle 3 LiveView，保留其[许可证](ThirdParty/Goggle3LiveView.LICENSE)。[上游源码](https://github.com/knpuma/goggle-3-liveview/tree/3edac3b5a3c1099a8cbe2e0dea180dcac33381a8)

视频解码由独立进程 FFmpeg 提供，按 LGPL 2.1 或更新版本编译和分发。[FFmpeg 源码发布页](https://ffmpeg.org/download.html)

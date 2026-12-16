import AppKit
import GogglesLink
import QuartzCore
import SwiftUI

@main
struct ToolkitApp: App {
    @NSApplicationDelegateAdaptor(ToolkitDelegate.self) private var delegate

    var body: some Scene {
        Window("Goggles Toolkit", id: "preview") {
            ToolkitView(model: delegate.model, analog: delegate.analog,
                        share: delegate.share, remote: delegate.remote)
                .frame(minWidth: 760, minHeight: 510)
        }
        .defaultSize(width: 980, height: 630)
        .windowResizability(.contentMinSize)
        .windowStyle(.hiddenTitleBar)
    }
}

@MainActor
final class ToolkitDelegate: NSObject, NSApplicationDelegate {
    let model = PreviewModel()
    let analog = AnalogPanelModel()
    let share = ShareModel()
    let remote = RemoteInputModel()

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        share.stop()
        model.stop()
        guard !isSettled else { return .terminateNow }
        let finish: () -> Void = { [weak self] in
            guard let self, self.isSettled else { return }
            self.model.onIdle = nil
            self.share.onIdle = nil
            self.model.onRecordingSettled = nil
            sender.reply(toApplicationShouldTerminate: true)
        }
        model.onIdle = finish
        share.onIdle = finish
        model.onRecordingSettled = finish
        return .terminateLater
    }

    private var isSettled: Bool {
        model.phase == .idle && model.recordingPhase == .idle && share.phase == .idle
    }
}

private enum Mode: String, CaseIterable {
    case receive = "接收画面"
    case share = "共享屏幕"
    case analog = "模拟图传"

    var icon: String {
        switch self {
        case .receive: "play.rectangle"
        case .share: "rectangle.on.rectangle"
        case .analog: "waveform"
        }
    }
}

private struct FloatingBar: ViewModifier {
    @Environment(\.accessibilityReduceTransparency) private var opaque
    @ViewBuilder func body(content: Content) -> some View {
        if #available(macOS 26, *), !opaque {
            content.glassEffect(.regular, in: .capsule)
        } else {
            content.background(Color(nsColor: .controlBackgroundColor), in: Capsule())
                .overlay(Capsule().strokeBorder(.primary.opacity(0.09)))
        }
    }
}

private struct ToolkitView: View {
    @Bindable var model: PreviewModel
    @ObservedObject var analog: AnalogPanelModel
    @Bindable var share: ShareModel
    let remote: RemoteInputModel
    @State private var mode = Mode.receive
    @State private var fullScreen = false
    @State private var settings = false
    @State private var guide = false
    @State private var displays = NSScreen.screens
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var locked: Bool {
        model.phase != .idle || model.recordingPhase != .idle || share.phase != .idle || analog.working
    }
    private var playing: Bool { model.phase == .playing }
    private var immersive: Bool { fullScreen && playing }
    private var isG3: Bool { model.goggles == .g3 }

    var body: some View {
        ZStack {
            Color(nsColor: .windowBackgroundColor).ignoresSafeArea()
            if !playing && mode != .analog {
                RadialGradient(colors: [.blue.opacity(scheme == .dark ? 0.14 : 0.085), .clear],
                               center: UnitPoint(x: 0.5, y: 0.38), startRadius: 5, endRadius: 385)
                    .ignoresSafeArea()
            }
            VStack(spacing: 0) {
                if !immersive { navigation }
                switch mode {
                case .receive:
                    if playing { preview } else { idleReceive }
                case .share: sharing
                case .analog:
                    if isG3 { AnalogPanel(model: analog, singleDevice: model.devices.count == 1) }
                    else { n3Support }
                }
                if !immersive && mode != .analog { controls }
            }
        }
        .ignoresSafeArea(.container, edges: immersive ? .all : [])
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEnterFullScreenNotification)) { _ in fullScreen = true }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didExitFullScreenNotification)) { _ in fullScreen = false }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didChangeScreenParametersNotification)) { _ in
            displays = NSScreen.screens
            if share.phase == .idle { share.display = CGMainDisplayID() }
        }
        .onExitCommand { if fullScreen { toggleFullScreen() } }
        .task {
            while !Task.isCancelled {
                model.refresh()
                if playing && isG3 && model.mirror { remote.refreshAvailability() }
                try? await Task.sleep(for: .milliseconds(900))
            }
        }
        .onAppear { model.receiving = mode == .receive }
        .onDisappear {
            analog.active = false
            model.receiving = false
            model.stop()
            share.reset()
            share.stop()
        }
    }

    private func select(_ next: Mode, _ goggles: Goggles) {
        guard !locked else { return }
        if model.goggles != goggles {
            model.goggles = goggles
            model.mirror = goggles == .n3
            share.wireless = goggles == .g3
        }
        settings = false
        guide = false
        model.clearNotice()
        share.reset()
        model.receiving = next == .receive
        analog.active = next == .analog && goggles == .g3
        withAnimation(reduceMotion ? nil : .easeOut(duration: 0.18)) { mode = next }
    }

    private var navigation: some View {
        ZStack {
            HStack(spacing: 2) {
                ForEach(Mode.allCases, id: \.self) { item in
                    Button { select(item, model.goggles) } label: {
                        Label(item.rawValue, systemImage: item.icon)
                            .font(.system(size: 13, weight: .medium))
                            .padding(.horizontal, 15).frame(height: 33)
                            .foregroundStyle(item == mode ? Color.primary : Color.secondary)
                            .background(item == mode ? Color.primary.opacity(0.095) : Color.clear, in: Capsule())
                            .contentShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .disabled(locked && mode != item)
                    .accessibilityAddTraits(mode == item ? .isSelected : [])
                    .help(locked && mode != item ? "请先结束当前操作" : item.rawValue)
                }
            }.padding(4).modifier(FloatingBar())
            HStack(spacing: 15) {
                Menu {
                    ForEach(Goggles.allCases, id: \.self) { device in
                        Button { select(mode, device) } label: {
                            if model.goggles == device { Label(device.rawValue, systemImage: "checkmark") }
                            else { Text(device.rawValue) }
                        }
                    }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "visionpro")
                        Text(model.goggles.rawValue).fontWeight(.semibold)
                        Image(systemName: "chevron.down").font(.caption)
                    }
                }
                .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize().disabled(locked)
                .help("选择眼镜型号")
                Spacer()
                if mode == .receive {
                    Button { settings.toggle() } label: { Image(systemName: "slider.horizontal.3") }
                        .popover(isPresented: $settings) { receiveSettings }
                        .help("接收与录制设置")
                }
                Button { guide.toggle() } label: { Image(systemName: "questionmark.circle") }
                    .popover(isPresented: $guide) { instructions }
                    .help("连接指南")
            }
            .buttonStyle(.plain)
            .font(.system(size: 15))
        }
        .padding(.horizontal, 26).padding(.top, 12).padding(.bottom, 10)
    }

    private var idleReceive: some View {
        VStack(spacing: 14) {
            Spacer(minLength: 8)
            DeviceArt(model: model.goggles).padding(.bottom, 10)
            Text(model.phase == .connecting ? "正在等待眼镜画面" : "在 Mac 上查看眼镜画面")
                .font(.system(size: 26, weight: .semibold))
            Text(model.message ?? receiveHint)
                .foregroundStyle(model.message == nil ? Color.secondary : .orange)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 540).fixedSize(horizontal: false, vertical: true)
            if model.phase == .idle && !model.canStart {
                Button("查看连接步骤") { guide.toggle() }.buttonStyle(.link)
            }
            Spacer(minLength: 12)
        }.frame(maxWidth: .infinity)
    }

    private var receiveHint: String {
        if model.devices.count > 1 { return "检测到多个 DJI 设备，请只保留一副眼镜。" }
        if model.devices.first?.inUseByAssistant == true { return "请先退出占用 USB 的 DJI Assistant 2。" }
        if model.mirror { return "需要眼镜端已运行 AG3N 屏幕镜像服务。仅连接 USB 不会安装组件。" }
        if !isG3 { return "N3 原厂 USB 图传尚未实机验证。也可以选择 AG3N 镜像。" }
        return model.devices.isEmpty ? "打开 Goggles 3，用 USB 数据线连接这台 Mac。" : "打开眼镜的图传分享与 OTG 有线连接，再开始接收。"
    }

    private var sharing: some View {
        VStack(spacing: 14) {
            Spacer(minLength: 4)
            DeviceArt(model: model.goggles, sending: true).padding(.bottom, 6)
            Text(share.phase == .sending ? "正在共享 Mac 屏幕" : "将 Mac 屏幕投到 \(model.goggles.rawValue)")
                .font(.system(size: 26, weight: .semibold))
            Text(share.message ?? shareHint)
                .foregroundStyle(share.message == nil ? Color.secondary : .orange)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 570).fixedSize(horizontal: false, vertical: true)
            if share.wireless && share.phase == .idle {
                HStack(spacing: 12) {
                    if !share.devices.isEmpty {
                        Picker("接收端", selection: $share.selected) {
                            Text("选择眼镜").tag(Renderer?.none)
                            ForEach(share.devices) { d in Text("\(d.name)  ·  \(d.host)").tag(Optional(d)) }
                        }.fixedSize().frame(maxWidth: 380)
                    }
                    Button(share.searching ? "正在搜索…" : "搜索设备", systemImage: "dot.radiowaves.left.and.right") {
                        share.discover()
                    }.disabled(share.searching).controlSize(.large)
                }.padding(.top, 3)
            }
            Spacer(minLength: 8)
        }.frame(maxWidth: .infinity)
    }

    private var shareHint: String {
        switch share.phase {
        case .stopping: return "正在关闭屏幕采集和视频连接…"
        case .connecting: return "正在连接接收端…"
        case .sending: return "已发送 \(share.frames) 帧  ·  1920 × 1080  ·  \(share.fps) fps"
        case .idle:
            if share.wireless {
                return share.selected == nil ? "连接同一 Wi-Fi，在眼镜上打开「更多 → 无线投屏」。" : "将共享整个显示器，包括通知。请核对接收设备和地址。"
            }
            return "需通过 USB 连接并在眼镜上运行 \(model.goggles.receiver)。共享整个显示器，不含音频。"
        }
    }

    private var controls: some View {
        HStack(spacing: 14) {
            if mode == .receive {
                status(playing ? "\(model.resolution)   \(model.fps) fps" : usbState, live: playing)
                Spacer()
                if playing {
                    if remote.available && isG3 && model.mirror {
                        Button("返回") { remote.send(.back) }
                        Button("确认") { remote.send(.ok) }
                    }
                    Button(recordingTitle, systemImage: model.recordingPhase == .idle ? "record.circle" : "stop.circle.fill") {
                        if model.recordingPhase == .recording { model.stopRecording() }
                        else if model.recordingFolder == nil { pickRecordingFolder(record: true) }
                        else { model.startRecording() }
                    }
                    .tint(.red).disabled(model.recordingPhase == .saving)
                    Button { toggleFullScreen() } label: { Image(systemName: "arrow.up.left.and.arrow.down.right") }
                        .help("全屏")
                } else {
                    Picker("视频来源", selection: $model.mirror) {
                        Text(isG3 ? "USB 图传" : "USB 图传（实验）").tag(false)
                        Text("AG3N 镜像").tag(true)
                    }.labelsHidden().fixedSize().disabled(locked)
                        .onChange(of: model.mirror) { model.clearNotice() }
                }
                Button(model.phase == .idle ? "开始接收" : "停止接收", systemImage: model.phase == .idle ? "play.fill" : "stop.fill") {
                    if model.phase == .idle { model.start() } else { model.stop() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(model.phase == .stopping || (model.phase == .idle && !model.canStart))
            } else {
                if isG3 {
                    Picker("传输方式", selection: $share.wireless) {
                        Text("Wi-Fi").tag(true)
                        Text("USB").tag(false)
                    }.pickerStyle(.segmented).labelsHidden().frame(width: 136).disabled(locked)
                        .onChange(of: share.wireless) { share.reset() }
                } else { status("USB · 实验性支持", live: share.phase == .sending) }
                Spacer()
                Picker("共享范围", selection: $share.display) {
                    ForEach(displays, id: \.self) { display in
                        let id = (display.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value
                        Text(display.localizedName).tag(id ?? CGMainDisplayID())
                    }
                }.labelsHidden().fixedSize().disabled(locked)
                Button(share.phase == .idle ? "开始共享" : "停止共享", systemImage: share.phase == .idle ? "airplayvideo" : "stop.fill") {
                    if share.phase == .idle { share.start(model.goggles) } else { share.stop() }
                }
                .buttonStyle(.borderedProminent)
                .tint(share.phase == .idle ? Color.accentColor : .red)
                .disabled(share.phase == .stopping || (share.phase == .idle && (share.wireless ? share.selected == nil : !oneUSB)))
            }
        }
        .controlSize(.large)
        .padding(.leading, 18).padding(.trailing, 10).padding(.vertical, 10)
        .frame(maxWidth: 820)
        .modifier(FloatingBar())
        .padding(.horizontal, 24).padding(.vertical, 20)
        .overlay(alignment: .top) {
            if mode == .receive, let problem = model.recordingMessage {
                Text(problem).font(.caption).foregroundStyle(.orange)
            }
        }
    }

    private var oneUSB: Bool { model.devices.count == 1 && model.devices.first?.inUseByAssistant == false }

    private var usbState: String {
        if model.phase == .connecting { return "等待画面" }
        if model.phase == .stopping { return "正在断开" }
        if model.devices.isEmpty { return "USB 未连接" }
        return oneUSB ? "已检测到 DJI 设备" : "USB 不可用"
    }

    private func status(_ title: String, live: Bool) -> some View {
        HStack(spacing: 8) {
            if model.phase == .connecting || model.phase == .stopping { ProgressView().controlSize(.small) }
            else { Circle().fill(live ? Color.green : (oneUSB ? .blue : .secondary.opacity(0.5))).frame(width: 8, height: 8) }
            Text(title).font(.callout.monospacedDigit()).foregroundStyle(.secondary)
        }
    }

    private var n3Support: some View {
        VStack(spacing: 14) {
            Image(systemName: "waveform").font(.system(size: 43, weight: .light)).foregroundStyle(.secondary)
            Text("Goggles N3").font(.title.bold())
            Text("此安装包仅适配 Goggles 3。为避免写错机型，已停用 N3 刷写。")
                .foregroundStyle(.secondary)
            Link("查看 OpenN3Display 的兼容说明", destination: URL(string:"https://github.com/nitinbngowda/OpenN3Display")!)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var receiveSettings: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("接收与录制").font(.headline)
            Toggle("连接后自动接收 USB 图传", isOn: $model.autoStartOnLaunch)
                .disabled(model.mirror)
            Divider()
            Text(model.recordingFolder?.path(percentEncoded: false) ?? "首次录制时选择文件夹")
                .font(.callout).foregroundStyle(.secondary).lineLimit(2).truncationMode(.middle)
            Button("选择保存位置…", systemImage: "folder") { settings = false; pickRecordingFolder() }
                .disabled(model.recordingPhase != .idle)
            if let file = model.savedRecording {
                Button("在访达中显示最近录制") { NSWorkspace.shared.activateFileViewerSelecting([file]) }
            }
        }.padding(20).frame(width: 302, alignment: .leading)
    }

    private var instructions: some View {
        VStack(alignment: .leading, spacing: 11) {
            Text("\(model.goggles.rawValue) 连接指南").font(.headline)
            if mode == .receive && !model.mirror {
                Text("1. 使用 USB 数据线连接已开机的眼镜，退出 DJI Assistant 2。")
                if isG3 {
                    Text("2. 在快捷菜单打开「通过 Wi-Fi 分享图传画面至移动设备」。视频仍通过 USB 传输。")
                    Text("3. 在「设置 → 关于」打开 OTG 有线连接。未连接飞行器时，请在相机高级设置中打开实景画面录制。")
                } else { Text("2. 连接图传并确认眼镜有画面。N3 的原厂 USB 接收仍在测试中。") }
            } else if mode == .receive {
                Text("需要已授权的 USB 连接，且眼镜上已有兼容 djAI 的 AG3N 服务。此模式会请求完整屏幕，包含菜单。")
                Link("查看 djAI", destination: URL(string: "https://github.com/SkinyShark/djAI")!)
            } else if mode == .share && share.wireless {
                Text("让 Mac 和眼镜接入同一 Wi-Fi，在眼镜的「更多」中打开无线投屏。搜索并选择眼镜，核对 IP 后再共享。")
                Text("局域网视频不加密，请使用可信网络。DLNA 会缓冲画面，不适合用来操控飞行器。")
            } else if mode == .share {
                Text("仅连接一副已授权 USB 调试的眼镜。先在眼镜端启动 \(model.goggles.receiver)，再选择显示器。应用不会替你安装接收端。")
                Link("查看接收端说明", destination: URL(string: isG3 ? "https://github.com/AndriiShramko/shramko-goggles-link" : "https://github.com/nitinbngowda/OpenN3Display")!)
            } else {
                Text("请核对设备和固件，保持供电。仅在模拟图传页面启用安装功能。")
            }
            if mode == .share { Text("共享包含整个显示器和通知，不含音频。").foregroundStyle(.secondary) }
            Divider()
            Link("DJI 官方固件管理", destination: URL(string: isG3 ? "https://www.dji.com/goggles-3/downloads" : "https://www.dji.com/goggles-n3/downloads")!)
        }.fixedSize(horizontal: false, vertical: true).padding(20).frame(width: 330, alignment: .leading)
    }
    private var recordingTitle: String {
        switch model.recordingPhase {
        case .idle: "开始录制"
        case .recording: "停止录制"
        case .saving: "正在保存"
        }
    }

    private func pickRecordingFolder(record: Bool = false) {
        let panel = NSOpenPanel()
        panel.title = "选择录制保存文件夹"
        panel.prompt = "设为保存位置"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.directoryURL = model.recordingFolder
        if let window = viewerWindow {
            panel.beginSheetModal(for: window) { response in
                if response == .OK, let folder = panel.url { model.chooseRecordingFolder(folder)
                    if record { model.startRecording() } }
            }
        }
    }

    private var viewerWindow: NSWindow? {
        NSApp.keyWindow ?? NSApp.mainWindow ?? NSApp.windows.first { $0.isVisible && $0.canBecomeMain }
    }

    private func toggleFullScreen() {
        viewerWindow?.toggleFullScreen(nil)
    }

    private var preview: some View {
        GeometryReader { geo in
            ZStack {
                Color.black
                VideoSurface(videoLayer: model.videoLayer)
                if remote.available && isG3 && model.mirror {
                    Color.clear.contentShape(Rectangle())
                        .onTapGesture { point in
                            let scale = min(geo.size.width / 1920, geo.size.height / 1080)
                            guard scale > 0 else { return }
                            let x = (point.x - geo.size.width / 2) / scale + 960
                            let y = (point.y - geo.size.height / 2) / scale + 540
                            if x >= 0, x < 1920, y >= 0, y < 1080 {
                                remote.tap(x: Int(x), y: Int(y))
                            }
                        }
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: immersive ? 0 : 16))
            .overlay(alignment: .topTrailing) {
                if immersive {
                    HStack {
                        if model.recordingPhase == .recording {
                            Button("停止录制", systemImage: "stop.circle.fill") { model.stopRecording() }.tint(.red)
                        }
                        Button("退出全屏", systemImage: "arrow.down.right.and.arrow.up.left") { toggleFullScreen() }
                    }.controlSize(.large).padding(18)
                }
            }
        }
        .padding(.horizontal, immersive ? 0 : 20)
        .accessibilityLabel("眼镜实时画面")
    }
}

private struct VideoSurface: NSViewRepresentable {
    let videoLayer: CALayer

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        view.wantsLayer = true
        view.layer = videoLayer
        videoLayer.backgroundColor = NSColor.black.cgColor
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {}
}

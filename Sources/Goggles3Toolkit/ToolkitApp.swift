import AppKit
import QuartzCore
import SwiftUI

@main
struct ToolkitApp: App {
    @NSApplicationDelegateAdaptor(ToolkitDelegate.self) private var delegate

    var body: some Scene {
        Window("Goggles3 Toolkit", id: "preview") {
            ToolkitView(model: delegate.model, analog: delegate.analog, remote: delegate.remote)
                .frame(minWidth: 820, minHeight: 488)
                .task {
                    var tick = 0
                    while !Task.isCancelled {
                        delegate.model.refresh()
                        if tick % 4 == 0 { delegate.remote.refreshAvailability() }
                        tick += 1
                        try? await Task.sleep(for: .milliseconds(750))
                    }
                }
                .onDisappear { delegate.model.stop() }
        }
        .defaultSize(width: 1080, height: 650)
        .commands {
            CommandMenu("模拟接收") {
                Button("一键安装模拟接收") { delegate.analog.install() }
                    .keyboardShortcut("a", modifiers: [.command, .shift])
                Button("恢复原厂界面") { delegate.analog.restore() }
                    .keyboardShortcut("r", modifiers: [.command, .shift])
                Divider()
                Button("刷新状态") { delegate.analog.refreshStatus() }
                    .keyboardShortcut("r", modifiers: [.command])
                Divider()
                Toggle("连接眼镜后自动安装", isOn: Binding(
                    get: { delegate.analog.autoInstall },
                    set: { delegate.analog.autoInstall = $0 }))
            }
        }
    }
}

@MainActor
final class ToolkitDelegate: NSObject, NSApplicationDelegate {
    let model = PreviewModel()
    let analog = AnalogPanelModel()
    let remote = RemoteInputModel()

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        model.stop()
        guard model.recordingPhase == .saving else { return .terminateNow }
        model.onRecordingSettled = { sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }
}

private struct ToolkitView: View {
    let model: PreviewModel
    @ObservedObject var analog: AnalogPanelModel
    let remote: RemoteInputModel
    @State private var fullScreen = false

    private let accent = Color(red: 0.34, green: 0.83, blue: 0.73)
    private let panel = Color(red: 0.085, green: 0.10, blue: 0.12)
    private let djiDownloads = URL(string: "https://www.dji.com/goggles-3/downloads")!

    var body: some View {
        HStack(spacing: 0) {
            preview
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            if !fullScreen {
                Divider()
                sidebar.frame(width: 315)
            }
        }
        .background(fullScreen ? Color.black : Color(red: 0.048, green: 0.06, blue: 0.075))
        .ignoresSafeArea(.container, edges: fullScreen ? .all : [])
        .preferredColorScheme(.dark)
        .tint(accent)
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEnterFullScreenNotification)) { _ in
            fullScreen = true
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didExitFullScreenNotification)) { _ in
            fullScreen = false
        }
        .onExitCommand {
            if fullScreen { toggleFullScreen() }
        }
    }

    private var preview: some View {
        VStack(alignment: .leading, spacing: 15) {
            if !fullScreen {
                HStack {
                    Text("Goggles 3 实时画面")
                        .font(.title3.weight(.semibold))
                    Spacer()
                    if model.phase == .playing {
                        Text(model.resolution)
                            .font(.callout.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    Button("全屏", systemImage: "arrow.up.left.and.arrow.down.right") {
                        toggleFullScreen()
                    }
                    .disabled(model.phase != .playing)
                }
            }
            GeometryReader { geo in
            ZStack {
                Color.black
                VideoSurface(videoLayer: model.videoLayer)
                if model.phase == .playing {
                    // Click-to-tap: map a click inside the fitted 1920x1080 video
                    // to goggles display coordinates and inject a tap.
                    Color.clear
                        .contentShape(Rectangle())
                        .onTapGesture { location in
                            let size = geo.size
                            let videoAspect = 1920.0 / 1080.0
                            let viewAspect = size.width / max(size.height, 1)
                            var w = size.width
                            var h = size.height
                            var ox = 0.0, oy = 0.0
                            if viewAspect > videoAspect {
                                w = size.height * videoAspect
                                ox = (size.width - w) / 2
                            } else {
                                h = size.width / videoAspect
                                oy = (size.height - h) / 2
                            }
                            let x = (location.x - ox) / w * 1920.0
                            let y = (location.y - oy) / h * 1080.0
                            guard x >= 0, x < 1920, y >= 0, y < 1080, remote.available else { return }
                            remote.tap(x: Int(x), y: Int(y))
                        }
                    VStack {
                        Spacer()
                        HStack(spacing: 14) {
                            Button("返回 BACK", systemImage: "arrow.uturn.backward") { remote.send(.back) }
                            Button("确认 OK", systemImage: "checkmark.circle") { remote.send(.ok) }
                        }
                        .controlSize(.large)
                        .buttonStyle(.borderedProminent)
                        .tint(.black.opacity(0.55))
                        .disabled(!remote.available)
                        .padding(.bottom, 24)
                    }
                }
                if model.phase != .playing {
                    VStack(spacing: 12) {
                        if model.phase == .connecting || model.phase == .stopping {
                            ProgressView()
                        } else {
                            Image(systemName: "viewfinder")
                                .font(.system(size: 48, weight: .ultraLight))
                                .foregroundStyle(accent)
                                .accessibilityHidden(true)
                        }
                        Text(previewTitle)
                            .font(.title3.weight(.medium))
                    }
                    .padding(24)
                }
            }
            }
            .accessibilityLabel("眼镜视频预览")
            .clipShape(RoundedRectangle(cornerRadius: fullScreen ? 0 : 14))
            .overlay(alignment: .topTrailing) {
                if fullScreen {
                    HStack {
                        if model.recordingPhase == .recording {
                            Button("停止录制", systemImage: "stop.circle.fill") { model.stopRecording() }
                                .tint(.red)
                        }
                        Button("退出全屏", systemImage: "arrow.down.right.and.arrow.up.left") { toggleFullScreen() }
                    }
                    .controlSize(.large)
                    .buttonStyle(.borderedProminent)
                    .padding(18)
                } else {
                    RoundedRectangle(cornerRadius: 14).strokeBorder(.white.opacity(0.12))
                        .allowsHitTesting(false)
                }
            }
        }
        .padding(fullScreen ? 0 : 22)
    }

    private var sidebar: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                VStack(alignment: .leading, spacing: 13) {
                    Label("USB 连接", systemImage: "cable.connector")
                        .font(.headline)
                    Label(connectionStatus, systemImage: connectionIcon)
                        .font(.callout)
                        .foregroundStyle(model.canStart || model.phase == .playing ? accent : Color.secondary)
                    Button {
                        if model.phase == .idle { model.start() } else { model.stop() }
                    } label: {
                        Text(model.phase == .idle ? "开始投屏" : "停止投屏")
                            .frame(maxWidth: .infinity)
                    }
                    .controlSize(.large)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.phase == .stopping || (model.phase == .idle && !model.canStart))
                    Toggle("打开 App 自动开始投屏", isOn: Binding(
                        get: { model.autoStartOnLaunch },
                        set: { model.autoStartOnLaunch = $0 }))
                        .toggleStyle(.switch)
                        .controlSize(.small)
                        .font(.callout)
                    if let message = model.message {
                        Text(message)
                            .font(.callout)
                            .foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Divider()
                recordingControls
                Divider()
                AnalogPanel(model: analog)
                Divider()
                VStack(alignment: .leading, spacing: 10) {
                    Text("眼镜设置").font(.headline)
                    Text("设置 → 关于 → OTG 有线连接")
                    Text("快捷菜单 → 通过 Wi-Fi 分享图传画面至移动设备")
                    Text("没有连接飞行器时，在高级相机设置里打开实景画面录制。")
                }
                .font(.callout)
                .foregroundStyle(.secondary)
                Divider()
                VStack(alignment: .leading, spacing: 10) {
                    Text("官方固件管理").font(.headline)
                    Button("打开 DJI Assistant 2", systemImage: "arrow.up.right.square") {
                        NSWorkspace.shared.open(
                            NSWorkspace.shared.urlForApplication(withBundleIdentifier: "DJI.Assistant") ?? djiDownloads
                        )
                    }
                    .disabled(model.phase != .idle)
                    .help("用于 DJI 官方固件管理")
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(22)
        }
        .background(panel)
    }

    private var recordingControls: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("录制", systemImage: "record.circle").font(.headline)
            if let folder = model.recordingFolder {
                Text(folder.path(percentEncoded: false))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                    .truncationMode(.middle)
                    .help(folder.path)
            }
            Button(model.recordingFolder == nil ? "选择保存文件夹" : "更改保存文件夹", systemImage: "folder") {
                pickRecordingFolder()
            }
            .disabled(model.recordingPhase != .idle)
            Button {
                if model.recordingPhase == .idle { model.startRecording() } else { model.stopRecording() }
            } label: {
                Label(recordingTitle, systemImage: model.recordingPhase == .idle ? "record.circle" : "stop.circle")
                    .frame(maxWidth: .infinity)
            }
            .controlSize(.large)
            .buttonStyle(.bordered)
            .tint(model.recordingPhase == .recording ? .red : accent)
            .disabled(model.recordingPhase == .saving ||
                (model.recordingPhase == .idle && (model.phase != .playing || model.recordingFolder == nil)))
            if let message = model.recordingMessage {
                Text(message).font(.callout).foregroundStyle(.orange)
            }
            if model.recordingPhase == .idle, let file = model.savedRecording {
                Button("在访达中显示最近录制", systemImage: "arrow.up.right.square") {
                    NSWorkspace.shared.activateFileViewerSelecting([file])
                }
                .help(file.lastPathComponent)
            }
        }
    }

    private var recordingTitle: String {
        switch model.recordingPhase {
        case .idle: "开始录制"
        case .recording: "停止录制"
        case .saving: "正在保存"
        }
    }

    private func pickRecordingFolder() {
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
                if response == .OK, let folder = panel.url { model.chooseRecordingFolder(folder) }
            }
        }
    }

    private var viewerWindow: NSWindow? {
        NSApp.keyWindow ?? NSApp.mainWindow ?? NSApp.windows.first { $0.isVisible && $0.canBecomeMain }
    }

    private func toggleFullScreen() {
        viewerWindow?.toggleFullScreen(nil)
    }

    private var previewTitle: String {
        switch model.phase {
        case .idle: model.devices.isEmpty ? "连接 DJI Goggles 3" : "等待投屏"
        case .connecting: "正在等待眼镜画面"
        case .playing: "实时画面"
        case .stopping: "正在释放 USB"
        }
    }

    private var connectionStatus: String {
        if model.phase == .playing { return "USB 投屏中" }
        if model.devices.isEmpty { return "未检测到眼镜" }
        if model.devices.count > 1 { return "请只连接一副 Goggles 3" }
        if model.devices.first?.inUseByAssistant == true { return "请退出正在占用 USB 的 DJI Assistant 2" }
        return "已识别 DJI Goggles 3"
    }

    private var connectionIcon: String {
        model.canStart || model.phase == .playing ? "checkmark.circle.fill" : "circle"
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

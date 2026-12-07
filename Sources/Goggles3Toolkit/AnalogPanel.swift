import AppKit
import Foundation
import G3AnalogCore
import SwiftUI

/// Sidebar model for the internal-SDR install/restore/status panel.
@MainActor
final class AnalogPanelModel: ObservableObject {
    @Published var phase: AnalogInstaller.Step = .idle
    @Published var status = AnalogInstaller.Status()
    @Published var logLines: [String] = []
    @Published var busy = false
    @Published var resourcesMissing = false
    /// Auto-install whenever the goggles show up on USB (persisted in UserDefaults).
    @Published var autoInstall: Bool {
        didSet { UserDefaults.standard.set(autoInstall, forKey: Self.autoKey) }
    }

    private static let autoKey = "g3.analog.autoInstall"
    private var lastAutoAttempt = Date.distantPast
    private var autoCooldown: TimeInterval = 150

    private(set) var resources: URL?
    private var installer: AnalogInstaller?
    private var timer: Timer?
    private var pollInFlight = false

    init() {
        autoInstall = UserDefaults.standard.bool(forKey: Self.autoKey)
        let url = Self.locateResources()
        resources = url
        resourcesMissing = (url == nil)
        if let url {
            installer = AnalogInstaller(resources: url) { [weak self] line in
                Task { @MainActor in self?.append(line) }
            }
        }
        timer = Timer.scheduledTimer(withTimeInterval: 2.5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refreshStatus() }
        }
        refreshStatus()
    }

    deinit { timer?.invalidate() }

    private static func locateResources() -> URL? {
        var candidates: [URL] = []
        if let env = ProcessInfo.processInfo.environment["G3_ANALOG_RESOURCES"] {
            candidates.append(URL(fileURLWithPath: env, isDirectory: true))
        }
        if let base = Bundle.main.resourceURL {
            candidates.append(base.appendingPathComponent("analog", isDirectory: true))
        }
        candidates.append(URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
            .appendingPathComponent("dist/Goggles3 Toolkit.app/Contents/Resources/analog", isDirectory: true))
        for url in candidates {
            let adb = url.appendingPathComponent("adb")
            let sdr = url.appendingPathComponent("sdr/s2_ap_bringup.py")
            if FileManager.default.fileExists(atPath: adb.path),
               FileManager.default.fileExists(atPath: sdr.path) {
                return url
            }
        }
        return nil
    }

    private func append(_ line: String) {
        logLines.append(line)
        if logLines.count > 200 { logLines.removeFirst(logLines.count - 200) }
    }

    /// If enabled, install as soon as the goggles appear on USB (stock or ADB mode).
    private func maybeAutoInstall() {
        guard autoInstall, !busy, status.usbPresent else { return }
        guard !status.adbPresent || !status.daemonRunning else { return }
        guard Date().timeIntervalSince(lastAutoAttempt) >= autoCooldown else { return }
        lastAutoAttempt = Date()
        append("检测到眼镜（USB），自动开始安装…")
        install()
    }

    func install() {
        guard !busy, let installer else { return }
        busy = true
        phase = .enablingADB
        logLines.removeAll()
        append("开始安装…")
        Task.detached(priority: .userInitiated) {
            let ok = installer.install()
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.phase = ok ? .done : .failed
                self.autoCooldown = ok ? 150 : 600
                self.busy = false
                self.refreshStatus()
            }
        }
    }

    func restore() {
        guard !busy, let installer else { return }
        autoInstall = false
        busy = true
        phase = .restoring
        append("恢复原厂 UI（已关闭自动安装）…")
        Task.detached(priority: .userInitiated) {
            let ok = installer.restore()
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.phase = ok ? .idle : .failed
                self.busy = false
                self.refreshStatus()
            }
        }
    }

    func refreshStatus() {
        guard !busy, !pollInFlight, let installer else { return }
        pollInFlight = true
        Task.detached(priority: .utility) {
            let newStatus = installer.status()
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.status = newStatus
                self.pollInFlight = false
                self.maybeAutoInstall()
            }
        }
    }
}

struct AnalogPanel: View {
    @ObservedObject var model: AnalogPanelModel
    private let accent = Color(red: 0.34, green: 0.83, blue: 0.73)

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("模拟接收（内部 SDR）", systemImage: "waveform.path.ecg")
                .font(.headline)
            if model.resourcesMissing {
                Text("安装资源未打包：请用 scripts/build-app.sh 构建 App。")
                    .font(.callout).foregroundStyle(.orange)
            } else {
                statusRows
                HStack(spacing: 8) {
                    Button {
                        model.install()
                    } label: {
                        if model.busy && (model.phase == .enablingADB || model.phase == .bringup
                                          || model.phase == .deploying || model.phase == .injectingUI) {
                            ProgressView().controlSize(.small)
                        } else {
                            Text("一键安装模拟接收")
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.busy)
                    Button("恢复原厂") { model.restore() }
                        .disabled(model.busy || !model.status.adbPresent)
                }
                .controlSize(.large)
                Toggle("连接眼镜后自动安装", isOn: $model.autoInstall)
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .font(.callout)
                if model.status.adbPresent {
                    Text("提示：ADB 模式下 OTG 数字投屏不可用；给眼镜断电重启即可恢复原厂状态（SDR 也会复位）。")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !model.logLines.isEmpty {
                    DisclosureGroup("安装日志") {
                        ScrollView {
                            VStack(alignment: .leading, spacing: 2) {
                                ForEach(Array(model.logLines.enumerated()), id: \.offset) { _, line in
                                    Text(line)
                                        .font(.caption2.monospaced())
                                        .foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                            .padding(6)
                        }
                        .frame(height: 130)
                        .background(Color.black.opacity(0.35))
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                    .font(.callout)
                }
            }
        }
    }

    private var statusRows: some View {
        VStack(alignment: .leading, spacing: 4) {
            if model.status.adbPresent {
                row("已连接 \(model.status.device)", ok: true)
            } else if model.status.usbPresent {
                row("已检测到眼镜 USB · ADB 未开启", ok: false)
            } else {
                row("未检测到眼镜（请连接 USB 数据线）", ok: false)
            }
            if model.status.adbPresent {
                row("固件 \(model.status.build) · root \(model.status.root ? "已获取" : "无")",
                    ok: model.status.root)
                row("SDR 守护进程 \(model.status.daemonRunning ? "运行中" : "未运行")"
                    + modeText + signalText,
                    ok: model.status.daemonRunning && (model.status.link ?? 0) == 1)
                if model.status.daemonRunning {
                    row("模拟画面 \(model.status.cvbs ? "已锁定（有视频）" : "未锁定")"
                        + (model.status.hsync.map { " · 行同步 \($0)" } ?? ""),
                        ok: model.status.cvbs)
                }
                row("眼镜 UI \(model.status.uiRunning ? "已注入模组" : "原厂") · 模组记录 \(model.status.modsLoaded)",
                    ok: model.status.modsLoaded > 0)
                if !model.status.lastScanHit.isEmpty {
                    Text("扫描：" + model.status.lastScanHit)
                        .font(.caption2.monospaced())
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
        }
    }

    private var modeText: String {
        let modes = ["digital", "analog", "scan"]
        let mode = modes[safe: model.status.mode ?? 0] ?? ""
        let freq = model.status.frequencyMHz.map { " \($0) MHz" } ?? ""
        return mode.isEmpty ? "" : " · \(mode)\(freq)"
    }

    private var signalText: String {
        var parts: [String] = []
        if let signal = model.status.signalDB { parts.append("\(signal) dBm") }
        if let frames = model.status.frames { parts.append("帧 \(frames)") }
        return parts.isEmpty ? "" : " · " + parts.joined(separator: " · ")
    }

    private func row(_ text: String, ok: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: ok ? "checkmark.circle.fill" : "circle")
                .font(.caption)
                .foregroundStyle(ok ? accent : Color.secondary)
            Text(text)
                .font(.callout)
                .foregroundStyle(ok ? Color.primary : Color.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

import AppKit
import G3AnalogCore
import SwiftUI

// Analog RX Installer — the macOS side of the Analog RX plugin.
//
// Scope: install / verify / control / restore the persistent Analog RX plugin on
// a DJI Goggles 3 (fw 01.00.1600, build 38460) over USB/ADB. It intentionally does
// not do video previewing; that lives in Goggles3 Toolkit.
//
// Plug-and-flash: with "自动刷写" on (default), the app watches USB, and as soon
// as supported goggles appear it runs the whole install (ADB enable → SELinux
// permissive → push payload → device_install.sh → reboot → verify → switch to
// analog) without further clicks.
//
// by Derek · https://aerocrafter.me

@main
struct AnalogRXInstallerApp: App {
    @NSApplicationDelegateAdaptor(InstallerDelegate.self) private var delegate

    var body: some Scene {
        Window("Analog RX Installer", id: "installer") {
            InstallerView(model: delegate.model)
                .frame(minWidth: 760, minHeight: 580)
        }
        .defaultSize(width: 880, height: 680)
        .commands {
            CommandMenu("Analog RX") {
                Button("安装 / 重装插件") { delegate.model.install() }
                    .keyboardShortcut("i", modifiers: [.command, .shift])
                Button("切到模拟") { delegate.model.selectAnalog() }
                Button("切回原生") { delegate.model.deselectAnalog() }
                Divider()
                Button("恢复原厂（卸钩子）") { delegate.model.restore(full: false) }
                Button("彻底恢复原厂…") { delegate.model.confirmFullRestore() }
                Divider()
                Button("刷新状态") { delegate.model.refresh() }
                    .keyboardShortcut("r", modifiers: [.command])
            }
        }
    }
}

@MainActor
final class InstallerDelegate: NSObject, NSApplicationDelegate {
    let model = InstallerModel()
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
final class InstallerModel: ObservableObject {
    @Published var status = AnalogRXStatus()
    @Published var busy = false
    @Published var logLines: [String] = []
    @Published var frequency = 5865
    @Published var message: String?
    @Published var resourcesMissing = false
    @Published var pluginBundled = false
    @Published var payloadVerified = false
    @Published var stepIndex = 0
    @Published var stepTotal = 0
    @Published var stepLabel = ""
    @Published var autoFlash: Bool {
        didSet { UserDefaults.standard.set(autoFlash, forKey: Self.autoKey) }
    }

    private static let autoKey = "analogrx.autoFlash"
    private var installer: AnalogInstaller?
    private var timer: Timer?
    private var pollInFlight = false
    private var lastAutoAttempt = Date.distantPast
    private var autoAttempts = 0
    private var lastUSBPresent = false

    init() {
        autoFlash = (UserDefaults.standard.object(forKey: Self.autoKey) as? Bool) ?? true
        if let url = Self.locateResources() {
            let installer = AnalogInstaller(resources: url) { [weak self] line in
                Task { @MainActor in self?.append(line) }
            }
            installer.onStep = { [weak self] index, total, label in
                Task { @MainActor in
                    guard let self else { return }
                    self.stepIndex = index
                    self.stepTotal = total
                    self.stepLabel = label
                }
            }
            self.installer = installer
            pluginBundled = installer.pluginAvailable()
        } else {
            resourcesMissing = true
        }
        if let installer {
            Task.detached(priority: .utility) {
                let ok = installer.pluginVerifyPayload()
                await MainActor.run { [weak self] in self?.payloadVerified = ok }
            }
        }
        timer = Timer.scheduledTimer(withTimeInterval: 2.5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refresh() }
        }
        refresh()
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
        candidates.append(
            URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
                .appendingPathComponent("dist/Analog RX Installer.app/Contents/Resources/analog", isDirectory: true)
        )
        for url in candidates {
            let adb = url.appendingPathComponent("adb")
            let duml = url.appendingPathComponent("g3-duml-adb")
            if FileManager.default.fileExists(atPath: adb.path),
               FileManager.default.fileExists(atPath: duml.path) {
                return url
            }
        }
        return nil
    }

    private func append(_ line: String) {
        logLines.append(line)
        if logLines.count > 400 { logLines.removeFirst(logLines.count - 400) }
    }

    func refresh() {
        guard !busy, !pollInFlight, let installer else { return }
        pollInFlight = true
        Task.detached(priority: .utility) {
            let newStatus = installer.pluginStatus()
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.status = newStatus
                self.pollInFlight = false
                self.maybeAutoFlash()
            }
        }
    }

    /// Plug-and-flash: start the whole install once, as soon as a supported,
    /// not-yet-installed goggles shows up on USB.
    private func maybeAutoFlash() {
        if !status.usbPresent {
            lastUSBPresent = false
            autoAttempts = 0
            return
        }
        let justAppeared = !lastUSBPresent
        lastUSBPresent = true
        guard autoFlash, pluginBundled, payloadVerified, !busy else { return }
        guard status.build == AnalogInstaller.AnalogRX.requiredBuild else {
            if justAppeared {
                message = "检测到眼镜，但固件是 \(status.buildLabel)，插件只支持 01.00.1600（38460），不会自动刷写。"
            }
            return
        }
        guard !status.installed else { return }
        guard autoAttempts < 2 else { return }
        guard Date().timeIntervalSince(lastAutoAttempt) > 60 else { return }
        lastAutoAttempt = Date()
        autoAttempts += 1
        message = "检测到可刷写的眼镜，自动开始安装（可在上方关闭「自动刷写」）…"
        install()
    }

    private func run(_ label: String, _ action: @escaping (AnalogInstaller) -> Bool) {
        guard !busy, let installer else { return }
        busy = true
        stepIndex = 0
        stepTotal = 0
        stepLabel = ""
        append("== \(label) ==")
        Task.detached(priority: .userInitiated) {
            let ok = action(installer)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.busy = false
                self.stepLabel = ""
                self.message = ok ? "\(label)：完成" : "\(label)：未完成，见下方日志"
                self.refresh()
            }
        }
    }

    func install() {
        guard !busy, let installer else { return }
        busy = true
        message = nil
        stepIndex = 0
        stepTotal = 8
        stepLabel = "准备设备"
        logLines.removeAll()
        append("== 安装 Analog RX 插件 ==")
        let frequency = frequency
        Task.detached(priority: .userInitiated) {
            let ok = installer.pluginInstall(frequencyMHz: frequency)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.busy = false
                self.stepLabel = ""
                self.message = ok ? "插件已安装，并已尝试切换到模拟输入。"
                                  : "安装未完成，见下方日志。"
                self.refresh()
            }
        }
    }

    func confirmFullRestore() {
        let alert = NSAlert()
        alert.messageText = "彻底恢复原厂？"
        alert.informativeText = "会删除 /blackbox/system/visor 运行时、移除 /vendor 钩子、恢复原厂 default.prop，并关闭 ADB。需要重启一次，之后再装插件要重新完整安装。"
        alert.alertStyle = .warning
        alert.addButton(withTitle: "彻底恢复")
        alert.addButton(withTitle: "取消")
        if alert.runModal() == .alertFirstButtonReturn {
            restore(full: true)
        }
    }

    func restore(full: Bool) {
        guard !busy, let installer else { return }
        busy = true
        stepIndex = 0
        stepTotal = full ? 3 : 2
        stepLabel = "恢复原厂"
        append(full ? "== 彻底恢复原厂 ==" : "== 恢复原厂（卸 /vendor 钩子）==")
        Task.detached(priority: .userInitiated) {
            let ok = installer.pluginRestore(full: full)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.busy = false
                self.stepLabel = ""
                self.message = ok ? "恢复完成。" : "恢复未完成，见下方日志。"
                self.refresh()
            }
        }
    }

    func selectAnalog() { run("切换到模拟输入") { $0.pluginSelectAnalog() } }
    func deselectAnalog() { run("切回原生画面") { $0.pluginDeselectAnalog() } }
    func applyFrequency() {
        let frequency = frequency
        run("设置频点 \(frequency) MHz") { $0.pluginSetFrequency(frequency) }
    }
}

// MARK: - View

struct InstallerView: View {
    @ObservedObject var model: InstallerModel
    private let accent = Color(red: 0.34, green: 0.83, blue: 0.73)

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            header
            if model.resourcesMissing {
                Text("安装资源缺失：请用 scripts/build-installer-app.sh 重新构建。")
                    .font(.callout)
                    .foregroundStyle(.orange)
            } else {
                preflightChips
                statusCard
                autoFlashRow
                actions
                if model.busy, model.stepTotal > 0 {
                    progressView
                }
                frequencyRow
                if let message = model.message {
                    Text(message).font(.caption).foregroundStyle(.orange)
                }
                logView
                footer
            }
        }
        .padding(16)
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Analog RX")
                    .font(.system(size: 26, weight: .semibold, design: .rounded))
                Text("DJI Goggles 3 · 5.8G 模拟图传插件 · macOS 安装器")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Text("by Derek")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var preflightChips: some View {
        HStack(spacing: 6) {
            chip("USB", model.status.usbPresent)
            chip("ADB", model.status.adbPresent)
            chip("Root", model.status.root)
            chip("固件 38460", model.status.build == "38460")
            chip("载荷校验", model.payloadVerified)
            chip(model.status.installed ? "已安装" : "未安装", model.status.installed)
            Spacer()
        }
    }

    private func chip(_ title: String, _ on: Bool) -> some View {
        Text(title)
            .font(.caption2)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(on ? accent.opacity(0.18) : Color.secondary.opacity(0.12),
                        in: Capsule())
            .foregroundStyle(on ? accent : Color.secondary)
    }

    private var statusCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Circle()
                    .fill(model.status.installed ? accent : Color.secondary.opacity(0.5))
                    .frame(width: 8, height: 8)
                Text(model.pluginBundled ? model.status.stateSummary : "App 内没有插件载荷。")
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if model.status.adbPresent {
                Text(model.statusDetail)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            if !model.status.adbPresent && model.status.usbPresent {
                Text("已检测到眼镜 USB，但 ADB 未开启：安装会自动用 DUML 打开（可逆）。")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.black.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))
    }

    private var autoFlashRow: some View {
        HStack(spacing: 8) {
            Toggle("插上 USB 自动刷写", isOn: $model.autoFlash)
                .toggleStyle(.switch)
                .controlSize(.small)
            Text("检测到支持固件且未安装的眼镜后，自动完成安装并重启（只自动尝试一次，失败会停下来等手动重试）。")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
        }
    }

    private var actions: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Button {
                    model.install()
                } label: {
                    if model.busy {
                        ProgressView().controlSize(.small)
                    } else {
                        Text(model.status.installed ? "重新刷写插件" : "一键刷写插件")
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(accent)
                Button("切到模拟") { model.selectAnalog() }
                    .disabled(model.busy || !model.status.installed)
                Button("切回原生") { model.deselectAnalog() }
                    .disabled(model.busy || !model.status.installed)
                Button("刷新状态") { model.refresh() }
                    .disabled(model.busy)
                Spacer()
            }
            .controlSize(.large)
            HStack(spacing: 8) {
                Button("恢复原厂（卸钩子）") { model.restore(full: false) }
                    .disabled(model.busy || !model.status.adbPresent)
                Button("彻底恢复原厂…") { model.confirmFullRestore() }
                    .disabled(model.busy || !model.status.adbPresent)
                Spacer()
            }
            .controlSize(.small)
        }
    }

    private var progressView: some View {
        VStack(alignment: .leading, spacing: 4) {
            ProgressView(value: Double(model.stepIndex), total: Double(max(model.stepTotal, 1)))
                .tint(accent)
            Text("步骤 \(model.stepIndex)/\(model.stepTotal) · \(model.stepLabel)")
                .font(.caption2)
                .foregroundStyle(.secondary)
        }
    }

    private var frequencyRow: some View {
        HStack(spacing: 8) {
            Text("频点").font(.callout)
            TextField("MHz", value: $model.frequency, format: .number)
                .frame(width: 72)
                .textFieldStyle(.roundedBorder)
            Button("设置频点") { model.applyFrequency() }
                .disabled(model.busy || !model.status.installed)
            Text("5470–5945 MHz（设备端 schema）")
                .font(.caption2)
                .foregroundStyle(.secondary)
            Spacer()
        }
        .controlSize(.small)
    }

    private var logView: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(model.logLines.enumerated()), id: \.offset) { _, line in
                        Text(line)
                            .font(.system(size: 11, design: .monospaced))
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                .padding(8)
            }
            .frame(minHeight: 150, maxHeight: .infinity)
            .background(Color.black.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
            .onChange(of: model.logLines.count) { _, _ in
                if let last = model.logLines.indices.last {
                    withAnimation { proxy.scrollTo(last, anchor: .bottom) }
                }
            }
        }
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("要求：G3 / e3t_zv902 / fw 01.00.1600（build 38460）；安装会临时切 SELinux permissive、写 /blackbox 与 /vendor 钩子，并重启眼镜一次。")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Text("恢复：只卸钩子会恢复原厂 /vendor/default.prop 并移走钩子；彻底恢复会删除 /blackbox/system/visor 并关闭 ADB。")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Text("aerocrafter.me/projects/analogrx.html")
                .font(.caption2)
                .foregroundStyle(.tertiary)
        }
    }
}

private extension InstallerModel {
    /// One-line device detail for the status card.
    var statusDetail: String {
        var parts = ["固件 \(status.buildLabel)"]
        if let battery = status.battery { parts.append("电量 \(battery)%") }
        switch status.defaultPropState {
        case "stock": parts.append("default.prop 原厂")
        case "modified": parts.append("default.prop 已注入")
        case "missing": parts.append("default.prop 缺失")
        default: parts.append("default.prop 未知")
        }
        parts.append(status.hooksInstalled ? "钩子在" : "钩子不在")
        parts.append(status.runtimePresent ? "运行时在" : "运行时不在")
        return parts.joined(separator: " · ")
    }
}

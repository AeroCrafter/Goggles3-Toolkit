import AppKit
import CoreGraphics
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
    @Published var deviceStatus = AnalogInstaller.DeviceToolsStatus()
    @Published var deviceToolsBusy = false
    @Published var analogBand = "A"
    @Published var analogChannel = 1
    @Published var analogFreq = 5865
    @Published var fccVolumeMessage: String?
    @Published var showFCCWizard = false
    @Published var fccArmedLocal = UserDefaults.standard.bool(forKey: "g3.fcc.armed")
    @Published var reverseActive = false
    @Published var reverseFrames = 0
    @Published var reverseMessage: String?
    // Analog RX store plugin (bundled payload, see AnalogRXPlugin.swift)
    @Published var pluginStatus = AnalogRXStatus()
    @Published var pluginAvailable = false
    @Published var pluginBusy = false
    @Published var pluginFrequency = 5865
    @Published var pluginMessage: String?
    @Published var pluginStepIndex = 0
    @Published var pluginStepTotal = 0
    @Published var pluginStepLabel = ""
    @Published var autoPluginInstall: Bool {
        didSet { UserDefaults.standard.set(autoPluginInstall, forKey: Self.autoPluginKey) }
    }

    /// One-line device detail used by the store-plugin section.
    var pluginDetailLine: String {
        let battery = pluginStatus.battery.map { " · 电量 \($0)%" } ?? ""
        let prop: String
        switch pluginStatus.defaultPropState {
        case "stock": prop = "原厂"
        case "modified": prop = "已注入"
        case "missing": prop = "缺失"
        default: prop = "未知"
        }
        return "固件 \(pluginStatus.buildLabel)\(battery) · default.prop \(prop)"
            + " · 钩子 \(pluginStatus.hooksInstalled ? "在" : "不在")"
            + (pluginStatus.runtimePresent ? " · 运行时在" : " · 运行时不在")
    }
    /// Auto-install whenever the goggles show up on USB (persisted in UserDefaults).
    @Published var autoInstall: Bool {
        didSet { UserDefaults.standard.set(autoInstall, forKey: Self.autoKey) }
    }

    private static let autoKey = "g3.analog.autoInstall"
    private static let autoPluginKey = "g3.plugin.autoInstall"
    private var lastPluginAutoAttempt = Date.distantPast
    private var pluginAutoAttempts = 0
    private var lastAutoAttempt = Date.distantPast
    private var autoCooldown: TimeInterval = 150

    private(set) var resources: URL?
    private var installer: AnalogInstaller?
    private var timer: Timer?
    private var pollInFlight = false

    init() {
        autoInstall = UserDefaults.standard.bool(forKey: Self.autoKey)
        autoPluginInstall = (UserDefaults.standard.object(forKey: Self.autoPluginKey) as? Bool) ?? true
        let url = Self.locateResources()
        resources = url
        resourcesMissing = (url == nil)
        if let url {
            installer = AnalogInstaller(resources: url) { [weak self] line in
                Task { @MainActor in self?.append(line) }
            }
            installer?.onStep = { [weak self] index, total, label in
                Task { @MainActor in
                    guard let self else { return }
                    self.pluginStepIndex = index
                    self.pluginStepTotal = total
                    self.pluginStepLabel = label
                }
            }
        }
        pluginAvailable = installer?.pluginAvailable() ?? false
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
        // The Analog RX store plugin replaces the boot path; the volatile ODJI
        // injection must not run on top of it.
        guard !pluginStatus.hooksInstalled else { return }
        guard Date().timeIntervalSince(lastAutoAttempt) >= autoCooldown else { return }
        lastAutoAttempt = Date()
        append("检测到眼镜（USB），自动开始安装…")
        install()
    }

    private func runDeviceTool(_ label: String, _ action: @escaping (AnalogInstaller) -> Bool) {
        guard !deviceToolsBusy, let installer else { return }
        deviceToolsBusy = true
        append("== \(label) ==")
        Task.detached(priority: .userInitiated) {
            let ok = action(installer)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.deviceToolsBusy = false
                self.append(ok ? "\(label)：完成" : "\(label)：未完成，请看上方日志")
                self.refreshStatus()
            }
        }
    }

    func gpsOff() { runDeviceTool("关闭眼镜 GPS") { $0.gpsOff() } }
    func gpsOn() { runDeviceTool("恢复眼镜 GPS") { $0.gpsOn() } }
    func fccOn() { runDeviceTool("写入 FCC 解锁文件") { $0.fccSet(true) } }
    func fccOff() { runDeviceTool("移除 FCC 解锁文件") { $0.fccSet(false) } }
    func fccAndGPSOff() { runDeviceTool("一键 FCC + 关 GPS") { $0.fccAndGPSOff() } }

    func setAnalog(_ on: Bool) {
        runDeviceTool(on ? "切换到模拟模式" : "切回数字模式") {
            $0.setAnalogMode(on, band: self.analogBand, channel: self.analogChannel, freqMHz: self.analogFreq)
        }
    }
    func showAnalogOverlay(_ show: Bool) {
        runDeviceTool(show ? "显示 ODJI 菜单" : "隐藏 ODJI 菜单") { $0.showAnalogOverlay(show) }
    }
    func tuneAnalog() {
        runDeviceTool("调谐到 \(analogBand)\(analogChannel) / \(analogFreq) MHz") {
            $0.setAnalogMode(true, band: self.analogBand, channel: self.analogChannel, freqMHz: self.analogFreq)
        }
    }
    func scanAnalog() { runDeviceTool("扫描模拟频道") { $0.searchAnalogChannels() } }
    func setCountryCodeUS() { runDeviceTool("设置 FCC 国家码 US") { $0.setCountryCodeUS() } }
    func markFCC(_ on: Bool) {
        setFCCArmedLocal(on)
        runDeviceTool(on ? "记录 FCC 已启用" : "记录 FCC 已关闭") { $0.setFCCMarker(on) }
    }
    func sendKey(_ key: String) { runDeviceTool("按键 \(key)") { $0.sendKey(key) } }

    /// The goggles' SD is not writable from our SELinux domain, so the
    /// reliable path is a guided remove-card/write-on-Mac flow.
    func openFCCWizard() { showFCCWizard = true }

    func setAnalogSwitch(_ on: Bool) {
        guard let installer else { return }
        deviceStatus.analogSwitch = on
        runDeviceTool(on ? "启用原厂列表 ANALOG 行" : "关闭原厂列表 ANALOG 行") {
            $0.setAnalogSwitch(on)
        }
    }

    /// Removable volumes currently mounted on the Mac (SD card readers etc.).
    func removableVolumes() -> [URL] {
        let keys: [URLResourceKey] = [.volumeNameKey, .volumeIsRemovableKey,
                                      .volumeIsInternalKey, .volumeIsBrowsableKey]
        let urls = FileManager.default.mountedVolumeURLs(
            includingResourceValuesForKeys: keys, options: []) ?? []
        return urls.filter { url in
            guard url.path != "/", url.lastPathComponent != "Macintosh HD" else { return false }
            let rv = try? url.resourceValues(forKeys: Set(keys))
            return rv?.volumeIsRemovable == true || rv?.volumeIsInternal == false
        }.sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    func writeFCC(to volume: URL) async -> Bool {
        guard let installer else { return false }
        let ok = await Task.detached(priority: .userInitiated) {
            installer.writeFCCFile(to: volume)
        }.value
        if ok { setFCCArmedLocal(true) }
        refreshStatus()
        return ok
    }

    func setFCCArmedLocal(_ on: Bool) {
        fccArmedLocal = on
        UserDefaults.standard.set(on, forKey: "g3.fcc.armed")
    }

    func ejectVolume(_ volume: URL) async -> Bool {
        await Task.detached(priority: .userInitiated) { () -> Bool in
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/sbin/diskutil")
            p.arguments = ["eject", volume.path]
            let pipe = Pipe()
            p.standardOutput = pipe
            p.standardError = pipe
            do { try p.run() } catch { return false }
            p.waitUntilExit()
            return p.terminationStatus == 0
        }.value
    }

    func removeCECrackConfig(_ volume: URL) async -> Bool {
        guard let installer else { return false }
        return await Task.detached(priority: .userInitiated) {
            installer.removeCECrackConfig(from: volume)
        }.value
    }

    func armFCCMarker() {
        setFCCArmedLocal(true)
        guard let installer else { return }
        Task.detached(priority: .utility) { _ = installer.setFCCMarker(true) }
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

    /// One click for the whole user objective: write the SD FCC flag / clear
    /// the CE crackconfig first (while the card volume is still mounted), then
    /// install the analog SDR receive stack, then arm FCC and turn GPS off.
    /// The install can switch USB from mass-storage/RNDIS to ADB, which is why
    /// the card is handled first.
    func oneClickAll() {
        guard !busy, let installer else { return }
        busy = true
        phase = .enablingADB
        logLines.removeAll()
        append("== 一键：模拟接收 + FCC + 关 GPS ==")
        let volume = removableVolumes().first
        Task.detached(priority: .userInitiated) {
            var sdOK = true
            if let volume {
                sdOK = installer.removeCECrackConfig(from: volume)
                if !installer.writeFCCFile(to: volume) { sdOK = false }
            }
            // mod_force_fcc reads its flag at UI load time, so set the FCC
            // marker BEFORE install() injects the stock UI; otherwise the
            // FCC patch is disabled for that session.
            let _ = installer.setFCCMarker(true)
            let _ = installer.gpsOff()
            let installOK = installer.install()
            let toolsOK = installOK ? installer.fccAndGPSOff() : false
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.phase = installOK ? .done : .failed
                self.autoCooldown = installOK ? 150 : 600
                self.busy = false
                let sd = volume == nil
                    ? "未检测到 SD 卷（请用 FCC 向导）"
                    : (sdOK ? "已写 FCC/清 CE" : "SD 写入失败")
                self.append("一键流程：模拟接收 \(installOK ? "完成" : "失败")；"
                    + "FCC/GPS \(toolsOK ? "完成" : "未完成")；\(sd)")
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

    // MARK: - Analog RX store plugin

    /// Plug-and-flash parity with the standalone installer: a supported,
    /// not-yet-installed goggles triggers the plugin install by itself (max two
    /// attempts per session, 60 s apart).
    private func maybeAutoPluginInstall() {
        guard autoPluginInstall, pluginAvailable, !busy, !pluginBusy else { return }
        guard pluginStatus.usbPresent else { pluginAutoAttempts = 0; return }
        guard pluginStatus.build == AnalogInstaller.AnalogRX.requiredBuild else { return }
        guard !pluginStatus.installed else { return }
        guard pluginAutoAttempts < 2 else { return }
        guard Date().timeIntervalSince(lastPluginAutoAttempt) > 60 else { return }
        lastPluginAutoAttempt = Date()
        pluginAutoAttempts += 1
        append("检测到可刷写的眼镜，自动开始安装 Analog RX 插件…")
        pluginInstall()
    }

    private func runAnalogRX(_ label: String, _ action: @escaping (AnalogInstaller) -> Bool) {
        guard !pluginBusy, let installer else { return }
        pluginBusy = true
        append("== \(label) ==")
        Task.detached(priority: .userInitiated) {
            let ok = action(installer)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.pluginBusy = false
                self.pluginMessage = ok ? "\(label)：完成" : "\(label)：未完成，请看上方日志"
                self.refreshStatus()
            }
        }
    }

    func pluginInstall() {
        guard !busy, !pluginBusy, let installer else { return }
        autoInstall = false
        busy = true
        pluginBusy = true
        phase = .enablingADB
        pluginMessage = nil
        pluginStepIndex = 0
        pluginStepTotal = 8
        pluginStepLabel = "准备设备"
        append("== 安装 \(AnalogInstaller.AnalogRX.pluginName) 插件 ==")
        let frequency = pluginFrequency
        Task.detached(priority: .userInitiated) {
            let ok = installer.pluginInstall(frequencyMHz: frequency)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.phase = ok ? .done : .failed
                self.pluginBusy = false
                self.busy = false
                self.pluginStepLabel = ""
                self.pluginMessage = ok ? "Analog RX 插件安装完成，已尝试切到模拟输入。"
                                      : "Analog RX 插件安装未完成，见上方日志。"
                self.refreshStatus()
            }
        }
    }

    func pluginRestore(full: Bool) {
        guard !busy, !pluginBusy, let installer else { return }
        autoInstall = false
        busy = true
        pluginBusy = true
        phase = .restoring
        pluginStepIndex = 0
        pluginStepTotal = full ? 3 : 2
        pluginStepLabel = "恢复原厂"
        append(full ? "== 彻底恢复原厂（卸载插件）==" : "== 恢复原厂（卸 /vendor 钩子）==")
        Task.detached(priority: .userInitiated) {
            let ok = installer.pluginRestore(full: full)
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.phase = ok ? .idle : .failed
                self.pluginBusy = false
                self.busy = false
                self.pluginStepLabel = ""
                self.pluginMessage = ok ? "原厂恢复完成。" : "原厂恢复未完成，见上方日志。"
                self.refreshStatus()
            }
        }
    }

    func pluginSelect() { runAnalogRX("切换到插件模拟输入") { $0.pluginSelectAnalog() } }
    func pluginDeselect() { runAnalogRX("切回原生画面") { $0.pluginDeselectAnalog() } }
    func pluginApplyFrequency() {
        let frequency = pluginFrequency
        runAnalogRX("设置插件频点 \(frequency) MHz") { $0.pluginSetFrequency(frequency) }
    }

    // MARK: - Reverse cast (Mac screen -> goggles over USB)

    func toggleReverseCast() {
        reverseActive ? stopReverseCast() : startReverseCast()
    }

    private func startReverseCast() {
        guard let installer else { return }
        guard status.adbPresent else {
            reverseMessage = "需要先开启 ADB。反向投屏使用 Shramko Goggles Link 管线（permissive + USB H.264）。"
            return
        }
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
            reverseMessage = "请在 系统设置 → 隐私与安全性 → 屏幕录制 中允许 Goggles3 Toolkit，然后重试。"
            return
        }
        reverseMessage = nil
        reverseActive = true
        reverseFrames = 0
        Task.detached(priority: .userInitiated) { [weak self] in
            let err = installer.startShramkoReverseCast(source: "desktop")
            await MainActor.run {
                guard let self else { return }
                if let err {
                    self.reverseMessage = err
                    self.reverseActive = false
                } else {
                    self.reverseMessage = "Shramko 管线已启动（~100 fps / 1080p）。停止时会恢复原厂 UI。"
                }
            }
        }
    }

    private func stopReverseCast() {
        reverseActive = false
        guard let installer else { return }
        Task.detached(priority: .userInitiated) {
            installer.stopShramkoReverseCast()
            await MainActor.run { [weak self] in
                self?.reverseMessage = "反向投屏已停止，眼镜恢复原厂 UI。"
                self?.reverseFrames = 0
            }
        }
    }

    func refreshStatus() {
        guard !busy, !pluginBusy, !pollInFlight, let installer else { return }
        pollInFlight = true
        let wantsAnalogRX = pluginAvailable
        Task.detached(priority: .utility) {
            let newStatus = installer.status()
            let tools = newStatus.adbPresent ? installer.deviceToolsStatus() : AnalogInstaller.DeviceToolsStatus()
            let plugin = wantsAnalogRX ? installer.pluginStatus() : AnalogRXStatus()
            await MainActor.run { [weak self] in
                guard let self else { return }
                self.status = newStatus
                self.deviceStatus = tools
                if wantsAnalogRX { self.pluginStatus = plugin }
                self.pollInFlight = false
                self.maybeAutoInstall()
                self.maybeAutoPluginInstall()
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
                Text("一键安装会先用 SELinux permissive + LD_PRELOAD 注入原厂 UI（临时内核状态，断电恢复）；SDR 载荷本身仍是易失的。")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Text(AnalogInstaller.firmwareCoverage)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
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
                    .disabled(model.busy || model.pluginStatus.hooksInstalled)
                    Button("恢复原厂") { model.restore() }
                        .disabled(model.busy || !model.status.adbPresent || model.pluginStatus.hooksInstalled)
                }
                .controlSize(.large)
                Button {
                    model.oneClickAll()
                } label: {
                    Label("一键：模拟接收 + FCC + 关 GPS", systemImage: "sparkles")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(model.busy || model.pluginStatus.hooksInstalled
                          || (!model.status.adbPresent && !model.status.usbPresent))
                Text("顺序：写 SD 的 ham_cfg_support/清 CE → 安装模拟接收 → FCC 标记/国家码 US + 关 GPS。没有 ADB 时安装会先尝试 DUML 开启。FCC 需断电重启验证。")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if model.pluginStatus.hooksInstalled {
                    Text("已检测到Analog RX 插件（/vendor 钩子）：上面的自研易失注入已停用，避免两套 UI 互相踩。要回到自研路线，先在下面对Analog RX 插件点「恢复原厂」。")
                        .font(.caption2)
                        .foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Toggle("连接眼镜后自动安装", isOn: $model.autoInstall)
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .font(.callout)
                Toggle(isOn: Binding(
                    get: { model.deviceStatus.analogSwitch },
                    set: { model.setAnalogSwitch($0) }
                )) {
                    Text("原厂列表 ANALOG 行（状态 → 切换 → 选择机型）")
                        .font(.callout)
                }
                .toggleStyle(.switch)
                .controlSize(.small)
                .disabled(model.deviceToolsBusy || !model.status.adbPresent)
                Text("加载 mod_analog_switch：追加 ANALOG 行，选中写 source analog，选回机型写 source digital。需要注入到显示正常的 UI 进程才会显示。")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Divider()
                Label("Analog RX 插件（Derek）", systemImage: "shippingbox")
                    .font(.headline)
                if model.pluginAvailable {
                    Text(model.pluginStatus.stateSummary)
                        .font(.callout)
                        .foregroundStyle(model.pluginStatus.installed ? Color.primary : Color.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if model.pluginStatus.adbPresent {
                        Text(model.pluginDetailLine)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                    Toggle("插上 USB 后自动刷写插件", isOn: $model.autoPluginInstall)
                        .toggleStyle(.switch)
                        .controlSize(.small)
                    if model.pluginBusy, model.pluginStepTotal > 0 {
                        ProgressView(value: Double(model.pluginStepIndex),
                                     total: Double(max(model.pluginStepTotal, 1)))
                        Text("步骤 \(model.pluginStepIndex)/\(model.pluginStepTotal) · \(model.pluginStepLabel)")
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                    HStack(spacing: 8) {
                        Button {
                            model.pluginInstall()
                        } label: {
                            if model.pluginBusy {
                                ProgressView().controlSize(.small)
                            } else {
                                Text(model.pluginStatus.installed ? "重装 Analog RX 插件" : "安装 Analog RX 插件")
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .disabled(model.busy)
                        Button("恢复原厂（卸钩子）") { model.pluginRestore(full: false) }
                            .disabled(model.busy || !model.pluginStatus.adbPresent)
                    }
                    .controlSize(.large)
                    if model.pluginStatus.installed {
                        HStack(spacing: 8) {
                            Button("切到模拟") { model.pluginSelect() }
                                .buttonStyle(.borderedProminent)
                            Button("切回原生") { model.pluginDeselect() }
                        }
                        .controlSize(.small)
                        .disabled(model.busy || !model.pluginStatus.adbPresent)
                        HStack(spacing: 6) {
                            TextField("MHz", value: $model.pluginFrequency, format: .number)
                                .frame(width: 62)
                            Button("设置频点") { model.pluginApplyFrequency() }
                        }
                        .textFieldStyle(.roundedBorder)
                        .controlSize(.small)
                        .disabled(model.busy || !model.pluginStatus.adbPresent)
                    }
                    Button(role: .destructive) {
                        model.pluginRestore(full: true)
                    } label: {
                        Text("彻底恢复原厂（删 visor 运行时 + 关 ADB）")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(model.busy || !model.pluginStatus.adbPresent)
                    if let message = model.pluginMessage {
                        Text(message).font(.caption).foregroundStyle(.orange)
                    }
                    Text("Analog RX 插件是持久安装：写 /blackbox/system/visor 运行时和 /vendor 的 5 个开机钩子，只支持 fw 01.00.1600（build 38460）。安装会重启眼镜，并与上面的自研易失注入互斥（安装前会先停掉 SDR 守护进程）。「恢复原厂（卸钩子）」恢复 /vendor/default.prop 并移走钩子；「彻底恢复」还会删运行时并把 ADB 关闭。")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Text("App 未打包Analog RX 插件载荷（ThirdParty/AnalogRX-Plugin）；用 scripts/build-app.sh 重新构建后可用。")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
                Divider()
                Label("FCC / HAM（microSD）", systemImage: "sdcard")
                    .font(.headline)
                Button("FCC 写入向导（SD 卡插 Mac / USB 存储模式）") { model.openFCCWizard() }
                    .buttonStyle(.borderedProminent)
                Text("向导会一步步提示：断电取卡 → 插 Mac → 写 0 字节 ham_cfg_support → 推出 → 插回眼镜开机。如果眼镜已经通过 USB 导出存储（Mac 上出现可移动卷），向导里直接选该卷即可，不用拔卡。固件会在开机时尝试读取；社区反馈部分 v01.00.1000 之后的固件可能忽略该文件，写入后请实测。")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if model.status.adbPresent {
                    Text("提示：ADB 模式下 OTG 数字投屏不可用；给眼镜断电重启即可恢复原厂状态（SDR 也会复位）。")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Divider()
                Label("模拟模式（Mac 控制）", systemImage: "slider.horizontal.3")
                    .font(.headline)
                if model.status.adbPresent {
                    HStack(spacing: 8) {
                        Button("切换到模拟") { model.setAnalog(true) }
                            .buttonStyle(.borderedProminent)
                        Button("切回数字") { model.setAnalog(false) }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    HStack(spacing: 8) {
                        Button("显示 ODJI 菜单") { model.showAnalogOverlay(true) }
                        Button("隐藏") { model.showAnalogOverlay(false) }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    HStack(spacing: 6) {
                        TextField("BAND", text: $model.analogBand)
                            .frame(width: 44)
                        TextField("CH", value: $model.analogChannel, format: .number)
                            .frame(width: 38)
                        TextField("MHz", value: $model.analogFreq, format: .number)
                            .frame(width: 58)
                        Button("调谐") { model.tuneAnalog() }
                        Button("扫描") { model.scanAnalog() }
                    }
                    .textFieldStyle(.roundedBorder)
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    HStack(spacing: 6) {
                        Button("↑") { model.sendKey("up") }
                        Button("↓") { model.sendKey("down") }
                        Button("←") { model.sendKey("left") }
                        Button("→") { model.sendKey("right") }
                        Button("OK") { model.sendKey("enter") }
                        Button("BACK") { model.sendKey("back") }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    .help("Mac 远程按键：su 域读不到 /dev/input 时用这个导航眼镜菜单")
                } else {
                    Text("打开 ADB 后可在这里切换 DIGITAL / ANALOG。")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
                Divider()
                Label("反向投屏（Mac → 眼镜）", systemImage: "rectangle.on.rectangle")
                    .font(.headline)
                if model.status.adbPresent {
                    Button(model.reverseActive ? "停止反向投屏" : "开始反向投屏") {
                        model.toggleReverseCast()
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.busy)
                    Text(model.reverseActive ? "已发送 \(model.reverseFrames) 帧 · 约 5 fps"
                                             : "把 Mac 主屏缩放到 640×360，经 USB 推到眼镜显示。")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    if let message = model.reverseMessage {
                        Text(message).font(.caption).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Text("需要系统「屏幕录制」权限；开始前会自动关闭 ODJI 叠加，停止后恢复。")
                    Text("实验性：fw1600 的显示缓冲不是线性 1920×1080 ARGB（dmabuf 映射最大约 40 KB），设备端 overlay 可能找不到 surface；G3 → Mac 投屏是主路径。")
                        .font(.caption2)
                        .foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                } else {
                    Text("需要 ADB / 模拟接收在线后使用。")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
                Divider()
                Label("眼镜工具箱", systemImage: "wrench.and.screwdriver")
                    .font(.headline)
                if model.status.adbPresent {
                    row("FCC/HAM \((model.deviceStatus.fccPresent || model.fccArmedLocal) ? "已写入（待开机验证）" : "未写入")",
                        ok: model.deviceStatus.fccPresent || model.fccArmedLocal)
                    row("GPS \(model.deviceStatus.gpsOff ? "已关闭（GNSS 无定位）" : "开启")",
                        ok: !model.deviceStatus.gpsOff)
                    if let root = model.deviceStatus.fccRoots.first {
                        Text("SD: \(root)")
                            .font(.caption2.monospaced())
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                    if !model.deviceStatus.sdrCountryCode.isEmpty {
                        Text("SDR 区域日志：\(model.deviceStatus.sdrCountryCode)")
                            .font(.caption2.monospaced())
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                    HStack(spacing: 8) {
                        Button("一键 FCC + 关 GPS") { model.fccAndGPSOff() }
                            .buttonStyle(.borderedProminent)
                            .disabled(model.deviceToolsBusy)
                        if model.deviceToolsBusy { ProgressView().controlSize(.small) }
                    }
                    .controlSize(.regular)
                    HStack(spacing: 8) {
                        Button("关闭 GPS") { model.gpsOff() }
                        Button("恢复 GPS") { model.gpsOn() }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    HStack(spacing: 8) {
                        Button("写入 FCC") { model.fccOn() }
                        Button("移除 FCC") { model.fccOff() }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    if let volume = model.removableVolumes().first {
                        Button("移除 CE 覆盖（crackconfig）") {
                            Task { _ = await model.removeCECrackConfig(volume) }
                        }
                        .controlSize(.small)
                        .help("crackconfig 是 CE/EU 覆盖文件，会强制 CE；FCC 用户请移除它。")
                    }
                    if let message = model.fccVolumeMessage {
                        Text(message).font(.caption2).foregroundStyle(.secondary)
                    }
                    HStack(spacing: 8) {
                        Button("国家码 US（持久）") { model.setCountryCodeUS() }
                        Button("记录 FCC 已启用") { model.markFCC(true) }
                        Button("记录关闭") { model.markFCC(false) }
                    }
                    .controlSize(.small)
                    .disabled(model.deviceToolsBusy)
                    Text("FCC 解锁文件在 microSD 根目录，由固件在开机时读取；若新固件忽略它，需要另找持久化入口。GPS 关闭是运行时电源门控，重启后自动恢复。")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                } else if model.status.usbPresent {
                    Text("打开 ADB 后才能设置 FCC/GPS（安装模拟接收会自动处理）。")
                        .font(.callout)
                        .foregroundStyle(.secondary)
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
        .sheet(isPresented: $model.showFCCWizard) {
            FCCWizardView(model: model)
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
                row("固件 \(model.status.build)"
                    + (model.status.sdrBuild.isEmpty ? "" : " · SDR \(model.status.sdrBuild)")
                    + " · root \(model.status.root ? "已获取" : "无")",
                    ok: model.status.root)
                row("SDR 守护进程 \(model.status.daemonRunning ? "运行中" : "未运行")"
                    + modeText + signalText,
                    ok: model.status.daemonRunning && (model.status.link ?? 0) == 1)
                if model.status.daemonRunning {
                    row("模拟画面 \(model.status.cvbs ? "已锁定（有视频）" : "未锁定")"
                        + (model.status.hsync.map { " · 行同步 \($0)" } ?? ""),
                        ok: model.status.cvbs)
                }
                row("眼镜 UI \(model.status.uiRunning ? "运行中" : "未运行") · "
                    + (model.status.customUI ? "已注入 \(model.status.modsLoaded) 个模组" : "原厂"),
                    ok: model.status.uiRunning && model.status.customUI)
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

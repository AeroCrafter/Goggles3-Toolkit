import Foundation

/// Drives the "Goggles 3 internal SDR" install pipeline from a Mac app/CLI.
///
/// The heavy device-side work is handled by the vendored OpenDJI payload and
/// its Python bringup script; this type owns the host orchestration: native
/// DUML ADB enable, payload deployment over adb, volatile Sparrow2 bringup,
/// daemon start, UI mod injection, status polling and stock restore.
///
/// Resource layout expected under `resources` (a directory in the app bundle):
///
///   adb                     platform-tools adb (arm64, ad-hoc signed)
///   g3-duml-adb             native DUML ADB-enable helper
///   OpenDJI-LICENSE
///   adb-NOTICE.txt
///   sdr/                    s2_ap_bringup.py, sparrow2_lk_dump.py,
///                           s2_ap_hook_g3.bin, s2_usb3_ctl
///   prebuilt/               die_probe, s2_usb3_ctl, s2_sdr_daemon,
///                           libodji_loader.so, mod_*.so, s2_ap_hook_g3.bin
///   themes/                 analog-menu theme directories
public final class AnalogInstaller: @unchecked Sendable {
    public enum Step: String {
        case idle = "空闲"
        case enablingADB = "打开 ADB"
        case deploying = "部署载荷"
        case bringup = "刷入 SDR"
        case startingDaemon = "启动守护进程"
        case injectingUI = "注入眼镜 UI"
        case scanning = "扫描频道"
        case restoring = "恢复原厂"
        case done = "完成"
        case failed = "失败"
    }

    /// Profile / firmware coverage for the volatile Sparrow2 bringup.
    /// The bringup reads the AP `do_system_init[omc_init]` slot first and
    /// aborts before patching when it does not match the profile.  So an
    /// unknown G3 firmware is refused rather than bricked; adding a firmware
    /// means adding its AP layout profile, not changing the hook address.
    public static let firmwareCoverage = "G3 fw 01.00.1400/1600 (e3t_zv902 profile) · N3 fw 01.00.0900 (e3t_zv300 profile) · 未知 AP 布局会先校验并中止"

    public struct Status: Sendable {
        public var usbPresent = false
        public var adbPresent = false
        public var device = ""
        public var build = ""
        public var sdrBuild = ""
        public var root = false
        public var daemonRunning = false
        public var uiRunning = false
        public var customUI = false
        public var modsLoaded = 0
        public var link: Int?
        public var signalDB: Int?
        public var frames: Int?
        public var frequencyMHz: Int?
        public var mode: Int?
        public var hsync: Int?
        public var cvbs = false
        public var lastScanHit = ""
        public var updatedAt = Date.distantPast

        public init() {}

        public var isReady: Bool {
            adbPresent && root && daemonRunning && link == 1
        }
    }

    public let resources: URL
    let log: @Sendable (String) -> Void

    /// Optional progress hook for the plugin flows: `(step, total, label)`.
    /// Called from the installer thread, so callers must hop to their own
    /// isolation (the apps marshal it onto the main actor).
    public var onStep: (@Sendable (Int, Int, String) -> Void)?

    public init(resources: URL, log: @escaping @Sendable (String) -> Void = { _ in }) {
        self.resources = resources
        self.log = log
    }

    // MARK: - Paths

    var adbURL: URL { resources.appendingPathComponent("adb") }
    private var dumlURL: URL { resources.appendingPathComponent("g3-duml-adb") }
    private var sdrURL: URL { resources.appendingPathComponent("sdr", isDirectory: true) }
    private var prebuiltURL: URL { resources.appendingPathComponent("prebuilt", isDirectory: true) }
    var deviceURL: URL { resources.appendingPathComponent("device", isDirectory: true) }
    private var shramkoURL: URL { resources.deletingLastPathComponent().appendingPathComponent("shramko", isDirectory: true) }
    private var reverseProcess: Process?

    // MARK: - Process helpers

    struct ProcessResult {
        var status: Int32
        var output: String
    }

    func environment(extraPythonPath: Bool = false) -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        var paths = [resources.path, sdrURL.path]
        if let existing = env["PATH"], !existing.isEmpty { paths.append(existing) }
        env["PATH"] = paths.joined(separator: ":")
        if extraPythonPath { env["PYTHONUNBUFFERED"] = "1" }
        return env
    }

    @discardableResult
    func run(_ executable: URL,
                     _ arguments: [String],
                     cwd: URL? = nil,
                     timeout: TimeInterval? = nil,
                     stream: ((String) -> Void)? = nil) -> ProcessResult {
        let process = Process()
        process.executableURL = executable
        process.arguments = arguments
        process.environment = environment()
        if let cwd { process.currentDirectoryURL = cwd }
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        var collected = ""
        let handle = pipe.fileHandleForReading
        handle.readabilityHandler = { fh in
            let data = fh.availableData
            guard !data.isEmpty else { return }
            guard let text = String(data: data, encoding: .utf8) else { return }
            collected += text
            if let stream {
                for line in text.split(separator: "\n") { stream(String(line)) }
            }
        }
        do {
            try process.run()
        } catch {
            handle.readabilityHandler = nil
            return ProcessResult(status: -1, output: "launch failed: \(error.localizedDescription)")
        }
        var watchdog: DispatchSourceTimer?
        if let timeout {
            let timer = DispatchSource.makeTimerSource(queue: .global(qos: .utility))
            timer.schedule(deadline: .now() + timeout)
            timer.setEventHandler { if process.isRunning { process.terminate() } }
            timer.resume()
            watchdog = timer
        }
        process.waitUntilExit()
        watchdog?.cancel()
        handle.readabilityHandler = nil
        return ProcessResult(status: process.terminationStatus, output: collected)
    }

    func adb(_ arguments: [String],
             timeout: TimeInterval? = nil,
             stream: ((String) -> Void)? = nil) -> ProcessResult {
        run(adbURL, arguments, timeout: timeout, stream: stream)
    }

    func adbShell(_ command: String,
                  timeout: TimeInterval? = nil,
                  stream: ((String) -> Void)? = nil) -> ProcessResult {
        adb(["shell", command], timeout: timeout, stream: stream)
    }

    // MARK: - Device discovery

    public func adbDevices() -> [String] {
        let r = adb(["devices", "-l"])
        guard r.status == 0 else { return [] }
        return r.output.split(separator: "\n").dropFirst().compactMap { line -> String? in
            let parts = line.split(whereSeparator: { $0 == " " || $0 == "\t" })
            guard parts.count >= 2, parts[1] == "device" else { return nil }
            return String(line)
        }
    }

    public func gogglesTransport() -> String? {
        for line in adbDevices() where line.contains("product:e3t_zv902") {
            if let range = line.range(of: "transport_id:") {
                return String(line[range.upperBound...].prefix(while: { $0.isNumber }))
            }
        }
        return nil
    }

    /// True when the goggles are enumerated on USB at all (stock DUML mode or ADB mode).
    public func gogglesUSBPresent() -> Bool {
        run(dumlURL, ["--presence"]).status == 0
    }

    func waitForADB(timeout: TimeInterval) -> Bool {
        let start = Date()
        let deadline = start.addingTimeInterval(timeout)
        var restartedServer = false
        while Date() < deadline {
            if gogglesTransport() != nil { return true }
            // After a USB re-enumeration the local adb server can be stale; restart it once.
            if !restartedServer, Date().timeIntervalSince(start) > 8 {
                restartedServer = true
                adb(["kill-server"])
                adb(["start-server"])
            }
            Thread.sleep(forTimeInterval: 0.5)
        }
        return false
    }

    /// Native DUML ADB-enable (MI04 vendor-bulk, 07/60..6f scan).
    @discardableResult
    public func enableADB() -> Bool {
        log("查找 DUML 私有接口（需要退出 DJI Assistant 2）…")
        let r = run(dumlURL, [])
        switch r.status {
        case 0:
            log("DUML 扫描已发送，等待眼镜重新枚举出 ADB…")
        case 1:
            log("未找到 DUML 接口：眼镜可能已在 ADB 模式，或 DJI Assistant 2 正占用接口。")
            if waitForADB(timeout: 3) { return true }
            return false
        default:
            log("打开 DUML 接口失败（可能被其他程序独占）。请退出 DJI Assistant 2 后重试。")
            return false
        }
        if waitForADB(timeout: 40) {
            log("ADB 已连接。")
            return true
        }
        log("等待 ADB 超时。请重新插拔数据线后重试。")
        return false
    }

    // MARK: - Payload deployment

    func push(_ source: URL, to remote: String) {
        let r = adb(["push", source.path, remote])
        if r.status != 0 {
            log("推送失败 \(source.lastPathComponent): \(r.output.trimmingCharacters(in: .whitespacesAndNewlines))")
        }
    }

    private func deployPayload() {
        adbShell("mkdir -p /data/local/tmp/odji/mods /data/local/tmp/odji/themes")
        push(prebuiltURL.appendingPathComponent("die_probe"), to: "/data/local/tmp/die_probe")
        push(prebuiltURL.appendingPathComponent("s2_usb3_ctl"), to: "/data/local/tmp/s2_usb3_ctl")
        push(prebuiltURL.appendingPathComponent("s2_sdr_daemon"), to: "/data/local/tmp/s2_sdr_daemon")
        adbShell("chmod 755 /data/local/tmp/die_probe /data/local/tmp/s2_usb3_ctl /data/local/tmp/s2_sdr_daemon")
        push(prebuiltURL.appendingPathComponent("libodji_loader.so"),
             to: "/data/local/tmp/odji/libodji_loader.so")
        for mod in ["mod_analog_menu.so", "mod_display_hook.so", "mod_input_guard.so",
                    "mod_menu_inject.so", "mod_reverse_view.so",
                    "mod_analog_switch.so"] {
            if mod == "mod_display_hook.so" {
                // Preloaded only; keeping it out of mods/ avoids the loader
                // double-initialising it (the 139 crash source).
                push(prebuiltURL.appendingPathComponent(mod),
                     to: "/data/local/tmp/odji/mod_display_hook.so")
            } else {
                push(prebuiltURL.appendingPathComponent(mod), to: "/data/local/tmp/odji/mods/\(mod)")
            }
        }
        if let extra = try? FileManager.default.contentsOfDirectory(at: prebuiltURL, includingPropertiesForKeys: nil) {
            for f in extra where f.lastPathComponent == "mod_sdr_view.so" || f.lastPathComponent == "mod_force_fcc.so" {
                _ = push(f, to: "/data/local/tmp/odji/mods/\(f.lastPathComponent)")
            }
        }
        if FileManager.default.fileExists(atPath: deviceURL.appendingPathComponent("odji_inject.sh").path) {
            _ = push(deviceURL.appendingPathComponent("odji_inject.sh"), to: "/data/local/tmp/odji_inject.sh")
            _ = adbShell("chmod 755 /data/local/tmp/odji_inject.sh")
        }
        let themes = resources.appendingPathComponent("themes", isDirectory: true)
        if let entries = try? FileManager.default.contentsOfDirectory(at: themes, includingPropertiesForKeys: nil) {
            for theme in entries where theme.hasDirectoryPath {
                let r = adb(["push", theme.path, "/data/local/tmp/odji/themes/"])
                if r.status != 0 { log("主题推送失败 \(theme.lastPathComponent)") }
            }
        }
        adbShell("chmod 644 /data/local/tmp/odji/libodji_loader.so /data/local/tmp/odji/mods/*.so; "
                 + "rmdir /data/local/tmp/odji/enabled 2>/dev/null; "
                 // fw 1600: the in-UI sidebar vtable relies on the stock
                 // dji_services domain; our su-domain UI can crash-loop if it
                 // patches the wrong object.  Keep it opt-in until verified.
                 + "rm -f /data/local/tmp/odji/menu-inject-on; "
                 + "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/overlay-on /data/local/tmp/odji/analog.cmd")
    }

    // MARK: - Python finder

    func pythonExecutable() -> URL? {
        let candidates = ["/usr/bin/python3", "/usr/local/bin/python3",
                          "/opt/homebrew/bin/python3", "/usr/bin/python"]
        for path in candidates where FileManager.default.isExecutableFile(atPath: path) {
            let r = run(URL(fileURLWithPath: path), ["-c", "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)"])
            if r.status == 0 { return URL(fileURLWithPath: path) }
        }
        return nil
    }

    /// The SPARROW2 UART console is a raw binary stream; keep only readable lines.
    static func sanitize(_ line: String) -> String {
        let scalars = line.unicodeScalars.filter { scalar in
            scalar.value >= 0x20 && scalar.value < 0x7F || scalar.value > 0x9F
        }
        let text = String(String.UnicodeScalarView(scalars)).trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return "" }
        // Drop raw Sparrow2 UART chatter; keep the bringup script's step lines.
        let noise = ["{dwc3", "{main entr}", "{odji_sdr}", "{hdvt", "{local_cmd}",
                     "{dev_mgr", "{cp_role", "{sdr_", "vendor request error",
                     "usbd_", "usb_conn_cb", "SDRAP", "dof", "ucom"]
        if text.hasPrefix("<") || noise.contains(where: { text.contains($0) }) { return "" }
        let printable = text.unicodeScalars.filter { $0.value >= 0x20 && $0.value < 0x7F }.count
        guard printable * 4 >= text.unicodeScalars.count * 3 else { return "" }
        return text.count > 220 ? String(text.prefix(220)) + "…" : text
    }

    // MARK: - Pipeline

    /// Full one-click install. Blocking; call from a background thread.
    public func install(runScan: Bool = true) -> Bool {
        log("固件兼容性: \(Self.firmwareCoverage)")
        log("=== 开始安装 G3 内部 SDR 模拟接收 ===")
        adb(["start-server"])
        var transport = gogglesTransport()
        if transport == nil {
            log("眼镜不在 ADB 模式，尝试通过 DUML 打开（一次性、可逆）…")
            guard enableADB() else {
                log("无法打开 ADB。请确认：USB 已连接、DJI Assistant 2 已退出。")
                return false
            }
            transport = gogglesTransport()
        }
        guard let transport else {
            log("未发现 e3t_zv902 ADB 设备。")
            return false
        }
        log("设备 transport_id = \(transport)")

        let rootCheck = adbShell("id")
        guard rootCheck.output.contains("uid=0") else {
            log("ADB shell 不是 root；请重新执行 DUML 步骤。")
            return false
        }
        log("root ADB 已就绪。")

        log("[1/5] 部署载荷与 UI 模组…")
        deployPayload()

        guard let python = pythonExecutable() else {
            log("未找到 Python 3.8+（用于一次性 bringup 脚本）。")
            return false
        }

        log("[2/5] 释放内部 SDR 接口并执行 Sparrow2 可逆刷入…")
        adbShell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.5")
        let bringup = sdrURL.appendingPathComponent("s2_ap_bringup.py")
        let r = run(python, [bringup.path], cwd: sdrURL, stream: { line in
            let clean = Self.sanitize(line)
            if !clean.isEmpty { self.log("  " + clean) }
        })
        guard r.status == 0 else {
            log("刷入失败（详见上方日志）。")
            return false
        }
        log("SDR hook 已在线（PING OK）。")

        log("[3/5] 启动 s2_sdr_daemon…")
        // setsid is required: a plain nohup child of the adb shell can get SIGHUP'd
        // when the USB session tears down (observed on a cold-start install).
        adbShell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.3; "
                 + "setsid /data/local/tmp/s2_sdr_daemon --daemon >/data/local/tmp/odji/sdr-daemon.log 2>&1 </dev/null & "
                 + "sleep 2; ps -A | grep '[s]2_sdr_daemon'")
        if runScan {
            adbShell("echo 'search common' >> /data/local/tmp/odji/analog.cmd")
            Thread.sleep(forTimeInterval: 8)
        }

        log("[4/5] 注入原厂 UI（permissive + LD_PRELOAD respawn）…")
        guard injectStockUI() else {
            log("⚠️ 原厂 UI 注入失败，回滚原厂状态…")
            restoreStockInject()
            return false
        }
        log("原厂 UI 已带 ODJI 模组运行（显示/物理键由 stock UI 处理）。")

        // Supervisor: the daemon must still be alive now. On a cold-start install the
        // first instance occasionally got reaped shortly after launch; restart it and
        // verify rather than leaving the goggles half-configured.
        var daemonAlive = false
        for attempt in 0..<3 {
            let pid = adbShell("pidof s2_sdr_daemon").output.trimmingCharacters(in: .whitespacesAndNewlines)
            if !pid.isEmpty { daemonAlive = true; break }
            log("守护进程不在，第 \(attempt + 1) 次重启…")
            adbShell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.3; "
                     + "setsid /data/local/tmp/s2_sdr_daemon --daemon >/data/local/tmp/odji/sdr-daemon.log 2>&1 </dev/null & "
                     + "sleep 2")
            Thread.sleep(forTimeInterval: 1.0)
        }
        log(daemonAlive ? "SDR 守护进程在线。" : "⚠️ SDR 守护进程未能保持运行（可再次点击安装）。")

        log("[5/5] 完成")
        let status = self.status()
        log(statusSummary(status))
        log("眼镜端：长按 BACK > 1.2 秒打开 ODJI 模拟菜单，选择 ANALOG 与 VTX 频道。")
        log("恢复原厂：点击「恢复原厂界面」或直接给眼镜断电重启。")
        return true
    }

    /// Permissive + manual stock-UI respawn (natartos-style, no /system writes).
    private func injectStockUI() -> Bool {
        let inject = deviceURL.appendingPathComponent("odji_inject.sh")
        let selinux = deviceURL.appendingPathComponent("selinux_permissive.py")
        if FileManager.default.fileExists(atPath: selinux.path), let python = pythonExecutable() {
            let dry = run(python, [selinux.path, "--dry-run"], cwd: deviceURL) { line in
                let clean = Self.sanitize(line)
                if !clean.isEmpty { self.log("  " + clean) }
            }
            if dry.output.contains("0x01000100") {
                log("SELinux 仍是 enforcing，切换 permissive（临时；断电恢复）…")
                let r = run(python, [selinux.path], cwd: deviceURL) { line in
                    let clean = Self.sanitize(line)
                    if !clean.isEmpty { self.log("  " + clean) }
                }
                if r.status != 0 { log("permissive 切换失败（可手动跑 selinux_permissive.py）。") }
            } else if dry.output.contains("0x01000000") {
                log("SELinux 已是 permissive，跳过内核写入。")
            } else {
                log("SELinux 状态未识别，跳过自动写入。")
            }
        }
        guard FileManager.default.fileExists(atPath: inject.path) else {
            log("缺少 odji_inject.sh（App 资源不完整）。"); return false
        }
        _ = push(inject, to: "/data/local/tmp/odji_inject.sh")
        adbShell("chmod 755 /data/local/tmp/odji_inject.sh; "
                 + "pkill -9 -x dji_glasses 2>/dev/null; sleep 1; "
                 + "setsid sh /data/local/tmp/odji_inject.sh </dev/null >/dev/null 2>&1 & sleep 6")
        let pid = adbShell("pidof dji_glasses").output.trimmingCharacters(in: .whitespacesAndNewlines)
        let hook = adbShell("cat /data/local/tmp/odji/display-hook.state 2>/dev/null").output
        let mods = adbShell("tail -40 /data/local/tmp/odji/loader.log 2>/dev/null | grep -c 'mod loaded' || echo 0").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        log("原厂 UI pid=\(pid.isEmpty ? "无" : pid)；loader 模组记录 \(mods)；display-hook \(hook.trimmingCharacters(in: .whitespacesAndNewlines))")
        return !pid.isEmpty && hook.contains("pushes=")
    }

    private func restoreStockInject() {
        adbShell("p=$(cat /data/local/tmp/odji/odji_inject.pid 2>/dev/null); [ -n \"$p\" ] && kill -9 $p 2>/dev/null; "
                 + "pkill -9 -x dji_glasses 2>/dev/null; sleep 1; rm -f /data/local/tmp/odji/odji_inject.pid; "
                 + "setprop dji.glasses_service 1; sleep 2")
        if let python = pythonExecutable() {
            let selinux = deviceURL.appendingPathComponent("selinux_permissive.py")
            if FileManager.default.fileExists(atPath: selinux.path) {
                _ = run(python, [selinux.path, "--restore"], cwd: deviceURL)
            }
        }
        _ = restoreStockUI()
    }

    /// Bring the init-managed stock UI back (upstream-proven property trigger).
    private func restoreStockUI() -> Bool {
        _ = adbShell("setprop dji.glasses_service 1; sleep 3")
        // The stock service runs in a different SELinux domain; pidof from the
        // su shell can be empty even when init reports it running.  Accept
        // either signal.
        let pid = adbShell("pidof dji_glasses").output.trimmingCharacters(in: .whitespacesAndNewlines)
        let svc = adbShell("getprop init.svc.dji_glasses").output.trimmingCharacters(in: .whitespacesAndNewlines)
        if !pid.isEmpty || svc == "running" { return true }
        _ = adbShell("setprop ctl.start dji_glasses; sleep 2")
        let pid2 = adbShell("pidof dji_glasses").output.trimmingCharacters(in: .whitespacesAndNewlines)
        let svc2 = adbShell("getprop init.svc.dji_glasses").output.trimmingCharacters(in: .whitespacesAndNewlines)
        return !pid2.isEmpty || svc2 == "running"
    }

    /// Stop our daemon and return the goggles to the stock UI.
    public func restore() -> Bool {
        log("=== 恢复原厂 UI / 数字链路 ===")
        adb(["start-server"])
        guard gogglesTransport() != nil else {
            log("眼镜未以 ADB 模式连接（可能已经是原厂状态）。")
            return true
        }
        adbShell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.5; "
                 + "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/overlay-on /data/local/tmp/odji/analog.cmd")
        // CMD_RESTORE_DIGITAL: hand the RF front end back to the stock hopping/scan setup.
        let restoreCtl = adbShell("/data/local/tmp/s2_usb3_ctl restore 2>&1")
        if !restoreCtl.output.isEmpty { log("SDR restore: " + restoreCtl.output.trimmingCharacters(in: .whitespacesAndNewlines)) }
        if restoreCtl.status != 0 {
            log("直接 restore 失败，改用 gpio0 复位 Sparrow2…")
            adbShell("setprop dji.sdrs_agent_service 0; sleep 0.4; "
                     + "echo 0 > /sys/class/gpio/gpio0/value 2>/dev/null; sleep 0.3; "
                     + "echo 1 > /sys/class/gpio/gpio0/value 2>/dev/null; sleep 1; "
                     + "setprop dji.sdrs_agent_service 1")
        }
        restoreStockInject()
        guard restoreStockUI() else {
            log("恢复原厂 UI 失败：请在眼镜上重新打开 OTG 或断电重启（所有改动都会消失）。")
            return false
        }
        log("已恢复原厂 UI。SDR hook 仍驻留内存，断电重启后完全消失。")
        return true
    }

    // MARK: - Goggles-side analog control (works even when physical input is unavailable)

    @discardableResult
    private func appendAnalogCommand(_ line: String) -> Bool {
        let r = adbShell("echo '\(line.replacingOccurrences(of: "'", with: ""))' >> /data/local/tmp/odji/analog.cmd")
        if r.status != 0 { log("写入 analog.cmd 失败。") }
        return r.status == 0
    }

    @discardableResult
    public func showAnalogOverlay(_ show: Bool) -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let r = show
            ? adbShell("touch /data/local/tmp/odji/analog-on")
            : adbShell("rm -f /data/local/tmp/odji/analog-on")
        return r.status == 0
    }

    /// Switch the Sparrow2 RF path between stock digital and analog RX.  This
    /// is the same command the goggles' ODJI menu writes; it is deliberately
    /// available from the Mac because the in-goggle 5-way reader needs stock
    /// UI-domain input access.
    @discardableResult
    public func setAnalogMode(_ on: Bool,
                              band: String = "A",
                              channel: Int = 1,
                              freqMHz: Int = 5865) -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        if on {
            _ = showAnalogOverlay(true)
            guard appendAnalogCommand("set-mode analog band \(band) ch \(channel) freq \(freqMHz)") else { return false }
        } else {
            _ = showAnalogOverlay(false)
            guard appendAnalogCommand("set-mode digital") else { return false }
        }
        // The daemon polls analog.cmd and retunes the RF; give it up to ~4 s.
        var mode: Int?
        var freq: Int?
        for _ in 0..<8 {
            Thread.sleep(forTimeInterval: 0.5)
            let text = adbShell("cat /data/local/tmp/odji/analog.status 2>/dev/null").output
            mode = nil; freq = nil
            for line in text.split(separator: "\n") {
                let parts = line.split(separator: "=", maxSplits: 1)
                guard parts.count == 2 else { continue }
                let v = String(parts[1]).trimmingCharacters(in: .whitespaces)
                if parts[0] == "mode" { mode = Int(v) }
                if parts[0] == "freq_mhz" { freq = Int(v) }
            }
            if on ? mode == 1 : mode == 0 { break }
        }
        log(on ? "模拟模式：mode=\(mode ?? -1) freq=\(freq ?? -1) MHz"
               : "数字模式：mode=\(mode ?? -1)")
        return on ? mode == 1 : mode == 0
    }

    /// Remote key injection for the in-goggles ODJI overlay.  The su-domain
    /// UI cannot read /dev/input, so the analog-menu mod consumes this file
    /// with the same am_input() path as the physical keys.
    @discardableResult
    public func sendKey(_ key: String) -> Bool {
        let allowed = Set(["back", "longback", "home", "up", "down", "left", "right", "enter", "ok"])
        guard allowed.contains(key) else {
            log("未知按键：\(key)")
            return false
        }
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let r = adbShell("echo '\(key)' >> /data/local/tmp/odji/key.cmd")
        if r.status != 0 { log("按键写入失败：\(key)") }
        return r.status == 0
    }

    @discardableResult
    public func searchAnalogChannels() -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        _ = showAnalogOverlay(true)
        return appendAnalogCommand("search all")
    }

    // MARK: - Reverse cast (Mac -> goggles over USB)

    // MARK: - Reverse cast via Shramko Goggles Link (verified ~100 fps on fw1600)

    /// Start the Shramko pipeline (Mac screen -> USB H.264 -> goggles receiver).
    /// Returns nil on success, or a human-readable error.
    public func startShramkoReverseCast(source: String = "desktop") -> String? {
        let script = shramkoURL.appendingPathComponent("mac/goggles_link_mac.py")
        guard FileManager.default.fileExists(atPath: script.path) else {
            return "缺少 shramko 反向投屏资源（Resources/shramko）"
        }
        let venv = shramkoURL.appendingPathComponent(".venv/bin/python")
        let python = FileManager.default.isExecutableFile(atPath: venv.path)
            ? venv : (pythonExecutable() ?? venv)
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            return "缺少 Python/pyusb 环境，请先运行 ThirdParty/shramko-goggles-link/mac/setup.sh"
        }
        stopShramkoReverseCast()
        let process = Process()
        process.executableURL = python
        process.arguments = [script.path, "--source", source]
        process.currentDirectoryURL = shramkoURL
        process.environment = {
            var env = ProcessInfo.processInfo.environment
            env["PYTHONUNBUFFERED"] = "1"
            var paths = [shramkoURL.path]
            if let existing = env["PATH"], !existing.isEmpty { paths.append(existing) }
            env["PATH"] = paths.joined(separator: ":")
            return env
        }()
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { fh in
            let data = fh.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            for line in text.split(separator: "\n") { self.log("[反投] " + line) }
        }
        do { try process.run() } catch {
            return "无法启动反向投屏：\(error.localizedDescription)"
        }
        reverseProcess = process
        log("反向投屏已启动（Shramko pipeline，source=\(source)）。")
        return nil
    }

    public func stopShramkoReverseCast() {
        if let p = reverseProcess, p.isRunning {
            p.interrupt()
            p.terminate()
        }
        reverseProcess = nil
        // Ask the receiver for its checked cleanup (restores stock UI / SELinux).
        let script = shramkoURL.appendingPathComponent("mac/goggles_link_mac.py")
        let venv = shramkoURL.appendingPathComponent(".venv/bin/python")
        guard FileManager.default.fileExists(atPath: script.path) else { return }
        let python = FileManager.default.isExecutableFile(atPath: venv.path)
            ? venv : (pythonExecutable() ?? venv)
        guard FileManager.default.isExecutableFile(atPath: python.path) else { return }
        let p = Process()
        p.executableURL = python
        p.arguments = [script.path, "--stop-receiver"]
        p.currentDirectoryURL = shramkoURL
        p.standardOutput = Pipe(); p.standardError = Pipe()
        try? p.run()
        p.waitUntilExit()
        log("反向投屏已停止（--stop-receiver rc=\(p.terminationStatus)）。")
    }

    /// Enable/disable the USB reverse-cast overlay.  It suppresses the SDR
    /// overlay (`sdr-view-off`) and the ODJI menu (`analog-on`) so the Mac
    /// frame is the only thing drawn.
    @discardableResult
    public func setReverseCast(_ on: Bool) -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        if on {
            adbShell("touch /data/local/tmp/odji/reverse-on /data/local/tmp/odji/sdr-view-off; "
                     + "rm -f /data/local/tmp/odji/analog-on")
        } else {
            adbShell("rm -f /data/local/tmp/odji/reverse-on /data/local/tmp/odji/sdr-view-off")
        }
        return true
    }

    /// Push exactly 64-byte header + 640x360 BGRA pixels.
    @discardableResult
    public func pushReverseFrame(_ data: Data) -> Bool {
        guard gogglesTransport() != nil else { return false }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("reverse-canvas.bin")
        do { try data.write(to: tmp, options: .atomic) } catch { return false }
        let r = adb(["push", tmp.path, "/data/local/tmp/odji/reverse-canvas.bin"])
        return r.status == 0
    }

    // MARK: - Independent device toggles (GPS / FCC)

    /// GPS receiver state is controlled through the Unisoc GNSS power gate.
    /// The stock dji_sys re-opens the gate once per second, so "off" is a
    /// small keeper loop (not a sysfs unbind, which is not cleanly reversible).
    public struct DeviceToolsStatus: Sendable {
        public var gpsStatus: Int?
        public var gpsKeeperPID: Int?
        public var fccRoots: [String] = []
        public var fccPresent = false
        public var fccMarker = false
        public var countryCode = ""
        public var sdrCountryCode = ""
        public var analogSwitch = false
        public init() {}
        public var gpsOff: Bool { gpsKeeperPID != nil && gpsStatus == 0 }
    }

    public func deviceToolsStatus() -> DeviceToolsStatus {
        var s = DeviceToolsStatus()
        adb(["start-server"])
        guard gogglesTransport() != nil else { return s }
        s.gpsStatus = Int(adbShell("cat /sys/devices/virtual/misc/gnss_common_ctl/gnss_status 2>/dev/null")
            .output.trimmingCharacters(in: .whitespacesAndNewlines))
        if let pid = Int(adbShell("cat /data/local/tmp/odji/gps_keeper.pid 2>/dev/null")
            .output.trimmingCharacters(in: .whitespacesAndNewlines)), pid > 0 {
            let alive = adbShell("kill -0 \(pid) 2>/dev/null").status == 0
            s.gpsKeeperPID = alive ? pid : nil
        }
        s.countryCode = adbShell("getprop persist.sys.country_code").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        s.fccRoots = sdRoots()
        let markerOut = adbShell("ls /data/local/tmp/odji/fcc-on /data/local/tmp/odji/force-fcc-on 2>/dev/null").output
        s.fccMarker = markerOut.contains("fcc-on")
        let onCard = s.fccRoots.contains {
            adbShell("ls \($0)/ham_cfg_support 2>/dev/null").output
                .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
        }
        s.fccPresent = s.fccMarker || onCard
        s.analogSwitch = !adbShell("ls /data/local/tmp/odji/analog-switch-on 2>/dev/null").output
            .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        // dji_sys logs the actual SDR region value it hands to the SDR agent
        // (the same path that ultimately feeds the RF region).
        let sdrLine = adbShell("tail -c 400000 /blackbox/system/system.log 2>/dev/null | grep 'IDS: sdr_country_code' | tail -1").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if !sdrLine.isEmpty { s.sdrCountryCode = sdrLine }
        return s
    }

    /// Flag for mod_analog_switch: append an ANALOG row to the stock
    /// Status -> Switch -> Select aircraft list.  The mod is deployed by
    /// install(); this only toggles its opt-in flag.
    @discardableResult
    public func setAnalogSwitch(_ on: Bool) -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let r = on
            ? adbShell("touch /data/local/tmp/odji/analog-switch-on")
            : adbShell("rm -f /data/local/tmp/odji/analog-switch-on")
        log(on ? "已启用原厂列表 ANALOG 行（重启/重新注入 UI 后生效）。"
               : "已关闭原厂列表 ANALOG 行。")
        return r.status == 0
    }

    /// A /data marker so the app can report "FCC armed" after a reboot even
    /// though the su domain cannot read the SD-card mount.
    public func setFCCMarker(_ on: Bool) -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let r = on
            ? adbShell("touch /data/local/tmp/odji/fcc-on /data/local/tmp/odji/force-fcc-on")
            : adbShell("rm -f /data/local/tmp/odji/fcc-on /data/local/tmp/odji/force-fcc-on")
        return r.status == 0
    }

    /// Persisted country-code hint.  It survives reboots; whether the stock
    /// service consumes it depends on the firmware/air unit.  Harmless as a
    /// companion to the SD-card HAM file.
    public func setCountryCodeUS() -> Bool {
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let r = adbShell("setprop persist.sys.country_code US")
        let v = adbShell("getprop persist.sys.country_code").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        log(v == "US" ? "国家码已设为 US（persist，重启保持）。" : "国家码设置未确认。")
        return r.status == 0 && v == "US"
    }

    private func sdRoots() -> [String] {
        let text = adbShell("mount 2>/dev/null").output
        var roots = Set<String>()
        for line in text.split(separator: "\n") {
            guard line.contains("sdcard") || line.contains("media_rw") else { continue }
            let parts = line.split(whereSeparator: { $0 == " " || $0 == "\t" })
            guard parts.count >= 3, parts[1] == "on" else { continue }
            let path = String(parts[2])
            if !path.contains("emulated") { roots.insert(path) }
        }
        return roots.sorted()
    }

    private func deployGPSKeeper() -> Bool {
        let src = resources.appendingPathComponent("gps_keeper.sh")
        guard FileManager.default.fileExists(atPath: src.path) else {
            log("缺少 gps_keeper.sh，无法关闭 GPS。")
            return false
        }
        adbShell("mkdir -p /data/local/tmp/odji")
        let r = adb(["push", src.path, "/data/local/tmp/odji/gps_keeper.sh"])
        guard r.status == 0 else { log("GPS keeper 推送失败。"); return false }
        adbShell("chmod 755 /data/local/tmp/odji/gps_keeper.sh")
        return true
    }

    /// Closes the GNSS power gate and keeps it closed until gpsOn().
    public func gpsOff() -> Bool {
        log("=== 关闭眼镜 GPS（可逆，GNSS 电源门控） ===")
        adb(["start-server"])
        guard gogglesTransport() != nil, deployGPSKeeper() else { return false }
        adbShell("p=$(cat /data/local/tmp/odji/gps_keeper.pid 2>/dev/null); "
                 + "[ -n \"$p\" ] && kill $p 2>/dev/null; rm -f /data/local/tmp/odji/gps_keeper.pid")
        adbShell("nohup /data/local/tmp/odji/gps_keeper.sh >/dev/null 2>&1 & "
                 + "echo $! > /data/local/tmp/odji/gps_keeper.pid")
        Thread.sleep(forTimeInterval: 1.5)
        let s = deviceToolsStatus()
        log(s.gpsOff ? "GPS 已关闭（GNSS 无定位）。" : "GPS 关闭未生效（keeper pid \(s.gpsKeeperPID ?? 0) status \(s.gpsStatus ?? -1)）。")
        return s.gpsOff
    }

    /// Stops the keeper and re-opens the GNSS power gate.
    public func gpsOn() -> Bool {
        log("=== 恢复眼镜 GPS ===")
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        adbShell("p=$(cat /data/local/tmp/odji/gps_keeper.pid 2>/dev/null); "
                 + "[ -n \"$p\" ] && kill $p 2>/dev/null; rm -f /data/local/tmp/odji/gps_keeper.pid; "
                 + "echo 1 > /sys/devices/virtual/misc/gnss_common_ctl/gnss_power_enable 2>/dev/null")
        Thread.sleep(forTimeInterval: 1)
        let s = deviceToolsStatus()
        log(s.gpsStatus == 1 ? "GPS 已恢复。" : "GPS 恢复未确认（status \(s.gpsStatus ?? -1)）。")
        return s.gpsStatus == 1
    }

    /// Creates/removes the empty ham_cfg_support file at the SD-card root.
    /// The goggles read it at boot; a power-cycle is required for FCC/HAM mode.
    public func fccSet(_ on: Bool) -> Bool {
        log("=== \(on ? "写入" : "移除") FCC/HAM 解锁文件 ===")
        adb(["start-server"])
        guard gogglesTransport() != nil else { return false }
        let roots = sdRoots()
        guard !roots.isEmpty else {
            log("未检测到 microSD 卡。FCC/HAM 解锁文件必须放在 SD 卡根目录，请插入卡后重试。")
            return false
        }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("ham_cfg_support")
        FileManager.default.createFile(atPath: tmp.path, contents: Data())
        defer { try? FileManager.default.removeItem(at: tmp) }
        var ok = true
        for root in roots {
            let target = root + "/ham_cfg_support"
            if on {
                let r = adb(["push", tmp.path, target])
                if r.status != 0 {
                    let s = adbShell(": > \(target)")
                    if s.status != 0 { ok = false; log("写入失败：\(target)") }
                }
            } else {
                let s = adbShell("rm -f \(target)")
                if s.status != 0 { ok = false; log("删除失败：\(target)") }
            }
        }
        if on && ok {
            _ = setFCCMarker(true)
            log("已写入 \(roots.count) 个 SD 卡根目录；请给眼镜断电重启以生效。文件会留在卡上，重启后保持。")
        } else if !on && ok {
            _ = setFCCMarker(false)
        }
        return ok
    }

    /// Mac-side fallback for the FCC file.  The goggles' /mnt/media_rw/sdcard0
    /// is not writable from the su domain, so the user can pop the microSD and
    /// let the Mac write the empty file at the volume root.
    public func writeFCCFile(to volume: URL) -> Bool {
        let target = volume.appendingPathComponent("ham_cfg_support", isDirectory: false)
        if FileManager.default.fileExists(atPath: target.path) {
            log("SD 卡根目录已存在 ham_cfg_support。")
            return true
        }
        guard FileManager.default.isWritableFile(atPath: volume.path) else {
            log("该卷不可写：\(volume.path)")
            return false
        }
        let ok = FileManager.default.createFile(atPath: target.path, contents: Data())
        if ok {
            // Record the intent on /data too; it survives reboots and lets the
            // app show "FCC armed" even though adb cannot read the SD mount.
            _ = setFCCMarker(true)
        }
        log(ok ? "已写入 \(target.path)（0 字节）；请插回眼镜并断电重启。文件会一直留在 SD 卡上，重启后保持。" : "写入失败：\(target.path)")
        return ok
    }

    public func removeFCCFile(from volume: URL) -> Bool {
        let target = volume.appendingPathComponent("ham_cfg_support", isDirectory: false)
        do {
            try FileManager.default.removeItem(at: target)
            _ = setFCCMarker(false)
            log("已移除 \(target.path)")
            return true
        } catch CocoaError.fileNoSuchFile {
            log("该卷没有 ham_cfg_support。")
            return true
        } catch {
            log("移除失败：\(error.localizedDescription)")
            return false
        }
    }

    /// Remove the CE-override `crackconfig` file from the SD root.  On fw1600
    /// the dji_sys crackconfig parser matches an EU country-code table
    /// (AT..SI) and forces CE; it is the opposite of the FCC `ham_cfg_support`
    /// flag and must not be left on the card if the user wants FCC.
    @discardableResult
    public func removeCECrackConfig(from volume: URL) -> Bool {
        let fm = FileManager.default
        var removed = false
        for name in ["crackconfig", "._crackconfig"] {
            let target = volume.appendingPathComponent(name, isDirectory: false)
            guard fm.fileExists(atPath: target.path) else { continue }
            do {
                try fm.removeItem(at: target)
                removed = true
                log("已移除 CE 覆盖文件 \(target.path)")
            } catch {
                log("移除 CE 覆盖失败：\(error.localizedDescription)")
                return false
            }
        }
        if !removed { log("SD 卡根目录没有 crackconfig（无 CE 覆盖）。") }
        return true
    }

    /// One combined action: FCC file (needs a power-cycle) + GPS off now.
    public func fccAndGPSOff() -> Bool {
        let fcc = fccSet(true)
        let gps = gpsOff()
        if fcc { log("提醒：FCC 需要断电重启；重启后模拟接收为易失方案，App 的「自动安装」可自动恢复。") }
        return fcc && gps
    }

    // MARK: - Status

    public func status() -> Status {
        var s = Status()
        s.updatedAt = Date()
        s.usbPresent = gogglesUSBPresent()
        adb(["start-server"])
        guard let transport = gogglesTransport() else { return s }
        s.adbPresent = true
        s.device = "e3t_zv902 · transport \(transport)"
        s.build = adbShell("getprop ro.build.version.incremental").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        s.sdrBuild = adbShell("getprop ro.dji.build.version").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        s.root = adbShell("id").output.contains("uid=0")
        s.daemonRunning = !adbShell("pidof s2_sdr_daemon").output
            .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let uiPid = adbShell("pidof dji_glasses").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let uiSvc = adbShell("getprop init.svc.dji_glasses").output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        // The stock UI runs in dji_services; pidof from the su shell can be
        // empty even though init reports it running.
        s.uiRunning = !uiPid.isEmpty || uiSvc == "running"
        // pidof sees the su-domain custom UI; the stock dji_services process is
        // hidden from the su shell.  Only trust loader.log when the custom UI
        // is actually alive, otherwise an old log makes the stock UI look
        // injected.
        s.customUI = !uiPid.isEmpty
        if s.customUI {
            let loaderLog = adbShell("tail -80 /data/local/tmp/odji/loader.log 2>/dev/null | grep -c 'mod loaded' || echo 0")
            s.modsLoaded = Int(loaderLog.output.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
        }
        // Never show RF link/frequency from a previous daemon as if it were
        // current: analog.status is a file left behind by the last run.
        let statusText = s.daemonRunning
            ? adbShell("cat /data/local/tmp/odji/analog.status 2>/dev/null").output
            : ""
        for line in statusText.split(separator: "\n") {
            let parts = line.split(separator: "=", maxSplits: 1)
            guard parts.count == 2 else { continue }
            let key = String(parts[0]), value = String(parts[1]).trimmingCharacters(in: .whitespaces)
            switch key {
            case "link": s.link = Int(value)
            case "signal_db": s.signalDB = Int(value)
            case "frames": s.frames = Int(value)
            case "freq_mhz": s.frequencyMHz = Int(value)
            case "mode": s.mode = Int(value)
            case "hsync": s.hsync = Int(value)
            case "cvbs": s.cvbs = (value == "1")
            default: break
            }
        }
        let scan = adbShell("head -6 /data/local/tmp/odji/scan-results.txt 2>/dev/null").output
        if let hit = scan.split(separator: "\n").last(where: { $0.hasSuffix("1") }) {
            s.lastScanHit = String(hit)
        }
        return s
    }

    public func statusSummary(_ s: Status) -> String {
        if !s.adbPresent {
            return s.usbPresent
                ? "已检测到眼镜 USB，但 ADB 未开启（点一键安装即可自动开启）。"
                : "未检测到眼镜 USB。"
        }
        let signal = s.signalDB.map { "\($0) dBm" } ?? "-"
        let mode = ["digital", "analog", "scan"][safe: s.mode ?? 0] ?? "-"
        let freq = s.frequencyMHz.map { " \($0) MHz" } ?? ""
        let sdr = s.sdrBuild.isEmpty ? "" : " · SDR \(s.sdrBuild)"
        let ui = s.customUI ? "注入 \(s.modsLoaded) 模组"
            : (s.uiRunning ? "原厂运行" : "未运行")
        return "设备 \(s.device) · fw \(s.build)\(sdr) · root \(s.root ? "是" : "否") · "
            + "守护进程 \(s.daemonRunning ? "运行" : "停止") · UI \(ui) · "
            + "\(mode)\(freq) · link \(s.link.map(String.init) ?? "-") · 信号 \(signal) · "
            + "画面\(s.cvbs ? "锁定" : "未锁定")"
    }
}

public extension Array {
    /// Bounds-checked access used by the status/UI formatting helpers.
    subscript(safe index: Int) -> Element? {
        guard index >= 0, index < count else { return nil }
        return self[index]
    }
}

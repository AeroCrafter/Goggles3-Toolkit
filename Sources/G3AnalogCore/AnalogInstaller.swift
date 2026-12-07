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

    public struct Status: Sendable {
        public var usbPresent = false
        public var adbPresent = false
        public var device = ""
        public var build = ""
        public var root = false
        public var daemonRunning = false
        public var uiRunning = false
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
    private let log: @Sendable (String) -> Void

    public init(resources: URL, log: @escaping @Sendable (String) -> Void = { _ in }) {
        self.resources = resources
        self.log = log
    }

    // MARK: - Paths

    private var adbURL: URL { resources.appendingPathComponent("adb") }
    private var dumlURL: URL { resources.appendingPathComponent("g3-duml-adb") }
    private var sdrURL: URL { resources.appendingPathComponent("sdr", isDirectory: true) }
    private var prebuiltURL: URL { resources.appendingPathComponent("prebuilt", isDirectory: true) }

    // MARK: - Process helpers

    private struct ProcessResult {
        var status: Int32
        var output: String
    }

    private func environment(extraPythonPath: Bool = false) -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        var paths = [resources.path, sdrURL.path]
        if let existing = env["PATH"], !existing.isEmpty { paths.append(existing) }
        env["PATH"] = paths.joined(separator: ":")
        if extraPythonPath { env["PYTHONUNBUFFERED"] = "1" }
        return env
    }

    @discardableResult
    private func run(_ executable: URL,
                     _ arguments: [String],
                     cwd: URL? = nil,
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
        process.waitUntilExit()
        handle.readabilityHandler = nil
        return ProcessResult(status: process.terminationStatus, output: collected)
    }

    private func adb(_ arguments: [String], stream: ((String) -> Void)? = nil) -> ProcessResult {
        run(adbURL, arguments, stream: stream)
    }

    private func adbShell(_ command: String, stream: ((String) -> Void)? = nil) -> ProcessResult {
        adb(["shell", command], stream: stream)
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

    private func waitForADB(timeout: TimeInterval) -> Bool {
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

    private func push(_ source: URL, to remote: String) {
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
                    "mod_menu_inject.so", "mod_sdr_view.so"] {
            push(prebuiltURL.appendingPathComponent(mod), to: "/data/local/tmp/odji/mods/\(mod)")
        }
        let themes = resources.appendingPathComponent("themes", isDirectory: true)
        if let entries = try? FileManager.default.contentsOfDirectory(at: themes, includingPropertiesForKeys: nil) {
            for theme in entries where theme.hasDirectoryPath {
                let r = adb(["push", theme.path, "/data/local/tmp/odji/themes/"])
                if r.status != 0 { log("主题推送失败 \(theme.lastPathComponent)") }
            }
        }
        adbShell("chmod 644 /data/local/tmp/odji/libodji_loader.so /data/local/tmp/odji/mods/*.so; "
                 + "rmdir /data/local/tmp/odji/enabled 2>/dev/null; touch /data/local/tmp/odji/menu-inject-on; "
                 + "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/overlay-on /data/local/tmp/odji/analog.cmd")
    }

    // MARK: - Python finder

    private func pythonExecutable() -> URL? {
        let candidates = ["/usr/bin/python3", "/usr/local/bin/python3",
                          "/opt/homebrew/bin/python3", "/usr/bin/python"]
        for path in candidates where FileManager.default.isExecutableFile(atPath: path) {
            let r = run(URL(fileURLWithPath: path), ["-c", "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)"])
            if r.status == 0 { return URL(fileURLWithPath: path) }
        }
        return nil
    }

    /// The SPARROW2 UART console is a raw binary stream; keep only readable lines.
    private static func sanitize(_ line: String) -> String {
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
        adbShell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.3; "
                 + "nohup /data/local/tmp/s2_sdr_daemon --daemon >/data/local/tmp/odji/sdr-daemon.log 2>&1 </dev/null & "
                 + "sleep 2; ps -A | grep '[s]2_sdr_daemon'")
        if runScan {
            adbShell("echo 'search common' >> /data/local/tmp/odji/analog.cmd")
            Thread.sleep(forTimeInterval: 8)
        }

        log("[4/5] 注入 dji_glasses UI 模组…")
        let preload = "/data/local/tmp/odji/libodji_loader.so /data/local/tmp/odji/mods/mod_display_hook.so"
        adbShell("setprop dji.glasses_service 0 2>/dev/null; setprop ctl.stop dji_glasses 2>/dev/null; sleep 1; "
                 + "p=$(pidof dji_glasses); [ -n \"$p\" ] && kill $p; sleep 2; "
                 + "ODJI_MODS_DIR=/data/local/tmp/odji/mods LD_PRELOAD='\(preload)' "
                 + "setsid /system/bin/dji_glasses -g -f >/data/local/tmp/odji/ui.log 2>&1 </dev/null & "
                 + "sleep 4; ps -A | grep -i glasses")
        let mods = adbShell("tail -80 /data/local/tmp/odji/loader.log 2>/dev/null | grep -c 'mod loaded' || echo 0")
        let count = Int(mods.output.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
        log("UI 模组加载记录：\(count) 条")
        // Render-health gate: the loader writes frames=/health= from the display hook.
        // If the injected UI never renders, roll back to the stock UI so the user is
        // not left with a dark screen (the exact failure mode observed once in testing).
        var healthy = false
        for _ in 0..<10 {
            Thread.sleep(forTimeInterval: 1.0)
            let frames = adbShell("cat /data/local/tmp/odji/frames 2>/dev/null").output
            if let range = frames.range(of: "frames=") {
                let value = frames[range.upperBound...].prefix(while: { $0.isNumber })
                if let n = Int(value), n > 0 { healthy = true; break }
            }
        }
        if !healthy {
            log("⚠️ 注入的 UI 未在 10 秒内出帧，自动回滚原厂状态…")
            adbShell("/data/local/tmp/s2_usb3_ctl restore 2>/dev/null; "
                     + "pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.5")
            _ = restoreStockUI()
            log("已回滚原厂 UI。请重试安装，或给眼镜断电重启。")
            return false
        }
        log("UI 渲染健康检查通过。")

        log("[5/5] 完成")
        let status = self.status()
        log(statusSummary(status))
        log("眼镜端：长按 BACK > 1.2 秒打开 ODJI 模拟菜单，选择 ANALOG 与 VTX 频道。")
        log("恢复原厂：点击「恢复原厂界面」或直接给眼镜断电重启。")
        return true
    }

    /// Bring the init-managed stock UI back (upstream-proven property trigger).
    private func restoreStockUI() -> Bool {
        _ = adbShell("setprop dji.glasses_service 1; sleep 3")
        var r = adbShell("pidof dji_glasses")
        if r.output.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            _ = adbShell("setprop ctl.start dji_glasses; sleep 2")
            r = adbShell("pidof dji_glasses")
        }
        return !r.output.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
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
        guard restoreStockUI() else {
            log("恢复原厂 UI 失败：请在眼镜上重新打开 OTG 或断电重启（所有改动都会消失）。")
            return false
        }
        log("已恢复原厂 UI。SDR hook 仍驻留内存，断电重启后完全消失。")
        return true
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
        s.root = adbShell("id").output.contains("uid=0")
        s.daemonRunning = !adbShell("pidof s2_sdr_daemon").output
            .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        s.uiRunning = !adbShell("pidof dji_glasses").output
            .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let loaderLog = adbShell("tail -80 /data/local/tmp/odji/loader.log 2>/dev/null | grep -c 'mod loaded' || echo 0")
        s.modsLoaded = Int(loaderLog.output.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
        let statusText = adbShell("cat /data/local/tmp/odji/analog.status 2>/dev/null").output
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
        return "设备 \(s.device) · fw \(s.build) · root \(s.root ? "是" : "否") · "
            + "守护进程 \(s.daemonRunning ? "运行" : "停止") · UI \(s.uiRunning ? "注入" : "原厂") · "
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

import Foundation
import GogglesLink

/// Remote input for the goggles: a small key/tap bridge used by the two
/// on-screen buttons ("BACK" / "OK") and by clicking the live video.
///
/// Transport: the bundled `adb` (Resources/analog/adb). If the goggles are in
/// stock USB/LiveView mode there is no ADB and the bridge reports unavailable;
/// once the debug channel (ADB, or the future USB-RNDIS UDP channel) is up the
/// same API drives the goggles.
@MainActor
@Observable
final class RemoteInputModel {
    enum Key: Int {
        case back = 4
        case ok = 23        // DPAD_CENTER
        case up = 19
        case down = 20
        case left = 21
        case right = 22
    }

    private(set) var available = false
    private(set) var statusText = "点击控制需要调试通道（ADB）；投屏模式下不可用"
    private(set) var lastAction: String?

    private let adbURL: URL?
    private var checking = false
    private var transport: String?

    init() {
        if let bundled = Bundle.main.url(forResource: "adb", withExtension: nil,
                                         subdirectory: "analog") {
            adbURL = bundled
        } else {
            adbURL = URL(fileURLWithPath: "/opt/homebrew/bin/adb")
        }
    }

    func refreshAvailability() {
        guard !checking, let adbURL else {
            available = false
            return
        }
        checking = true
        Task.detached(priority: .utility) {
            let out = Self.run(adbURL, ["devices", "-l"])
            let id = try? Goggles.g3.transport(in: out)
            let present = id != nil
            await MainActor.run {
                self.transport = id
                self.available = present
                self.checking = false
                if present {
                    self.statusText = "点击控制已连接（ADB 调试模式）"
                } else {
                    self.statusText = "点击控制需要调试通道（ADB）；投屏模式下不可用"
                }
            }
        }
    }

    func send(_ key: Key) {
        lastAction = "key \(key.rawValue)"
        // The injected stock UI reads evdev via MxUserInput; Android `input` is
        // only a fallback (it does not reach that reader).
        if let ev = Self.evdevKey(for: key) {
            run(["shell", EvdevSend.command(ev)])
        }
        run(["shell", "input", "keyevent", String(key.rawValue)])
        // Custom ODJI UI bridge (analog-menu mod) reads this file when running.
        let name: String = {
            switch key {
            case .back: return "back"
            case .ok: return "enter"
            case .up: return "up"
            case .down: return "down"
            case .left: return "left"
            case .right: return "right"
            }
        }()
        run(["shell", "echo \(name) > /data/local/tmp/odji/key.cmd"])
    }

    /// Tap the goggles screen at (x, y) in 1920x1080 display coordinates.
    func tap(x: Int, y: Int) {
        lastAction = "tap \(x),\(y)"
        run(["shell", "input", "tap", String(x), String(y)])
    }

    private static func evdevKey(for key: Key) -> EvdevSend.Key? {
        switch key {
        case .back: return .back
        case .ok: return .enter
        case .up: return .up
        case .down: return .down
        case .left: return .left
        case .right: return .right
        }
    }

    private func run(_ args: [String]) {
        guard available, let transport, let adbURL else { return }
        Task.detached(priority: .userInitiated) {
            _ = Self.run(adbURL, ["-t", transport] + args)
        }
    }

    private nonisolated static func run(_ adb: URL, _ args: [String]) -> String {
        let process = Process()
        process.executableURL = adb
        process.arguments = args
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        do {
            try process.run()
        } catch {
            return ""
        }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return String(data: data, encoding: .utf8) ?? ""
    }
}

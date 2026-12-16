import AppKit
import GogglesLink
import Observation

@MainActor @Observable
final class ShareModel {
    enum Phase { case idle, connecting, sending, stopping }
    var wireless = true
    var devices = [Renderer]()
    var selected: Renderer?
    var display = CGMainDisplayID()
    private(set) var phase = Phase.idle
    private(set) var searching = false
    private(set) var message: String?
    private(set) var fps = 0
    private(set) var frames = 0
    private var session: ScreenShare?
    private var searchTask: Task<Void, Never>?
    var onIdle: (() -> Void)?

    func reset() {
        searchTask?.cancel()
        searchTask = nil
        searching = false
        selected = nil
        devices = []
        message = nil
    }

    func discover() {
        guard phase == .idle, !searching else { return }
        reset()
        searching = true
        searchTask = Task {
            do {
                let results = try await Renderer.discover()
                guard !Task.isCancelled else { return }
                devices = results
                if results.isEmpty { message = "未找到接收端。请将眼镜与 Mac 连到同一 Wi-Fi，再打开「更多 → 无线投屏」。" }
            } catch {
                guard !Task.isCancelled else { return }
                message = error.localizedDescription
            }
            searching = false
        }
    }

    func start(_ goggles: Goggles) {
        guard phase == .idle, !searching else { return }
        let destination: Destination
        if wireless {
            guard goggles == .g3, let selected, devices.contains(selected) else { return }
            destination = .wireless(selected)
        } else {
            guard let adb = Bundle.main.url(forResource: "adb", withExtension: nil, subdirectory: "analog") else {
                message = "缺少 USB 组件，请打开完整版工具箱。"
                return
            }
            destination = .usb(goggles, adb: adb)
        }
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
            message = "请在「系统设置 → 隐私与安全性 → 屏幕与系统音频录制」允许工具箱，随后重新打开应用。"
            return
        }
        let link = ScreenShare(destination: destination)
        session = link
        phase = .connecting
        message = nil
        frames = 0
        fps = 0
        let screen = display
        Task {
            do {
                try await link.run(displayID: screen) { count, rate in
                    Task { @MainActor in
                        guard self.session === link, self.phase != .stopping else { return }
                        self.frames = count
                        self.fps = rate
                        self.phase = .sending
                    }
                }
            } catch { if self.phase != .stopping { self.message = error.localizedDescription } }
            session = nil
            phase = .idle
            onIdle?()
        }
    }

    func stop() {
        guard let session else { return }
        phase = .stopping
        session.stop()
    }
}

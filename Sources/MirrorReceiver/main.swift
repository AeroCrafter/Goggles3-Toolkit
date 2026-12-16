import Foundation
import GogglesLink

guard CommandLine.arguments.count == 2, let model = Goggles(rawValue: CommandLine.arguments[1]),
      let adb = Bundle.main.executableURL?.deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Resources/analog/adb") else { exit(2) }

nonisolated(unsafe) var stopped: sig_atomic_t = 0
signal(SIGTERM) { _ in stopped = 1 }
signal(SIGINT) { _ in stopped = 1 }
signal(SIGPIPE, SIG_IGN)
do {
    try ScreenMirror.run(model, adb: adb, stopped: { stopped != 0 }) {
        try FileHandle.standardOutput.write(contentsOf: $0)
    }
} catch {
    if stopped == 0 {
        FileHandle.standardError.write(Data(error.localizedDescription.utf8))
        exit(7)
    }
}

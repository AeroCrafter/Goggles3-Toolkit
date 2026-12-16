import CoreMedia
import CoreGraphics
import Foundation
import GogglesVideo
import GogglesLink
import OSLog
import Observation
import QuartzCore

@MainActor
@Observable
final class PreviewModel {
    enum Phase {
        case idle, connecting, playing, stopping
    }

    enum RecordingPhase {
        case idle, recording, saving
    }

    var goggles = Goggles.g3
    var mirror = false
    var receiving = true
    var onIdle: (() -> Void)?
    private(set) var fps = 0
    private var count = 0
    private var sampleDate = ContinuousClock.now
    private(set) var devices: [USBGoggles] = []
    private(set) var phase = Phase.idle
    private(set) var message: String?
    private(set) var recordingPhase = RecordingPhase.idle
    private(set) var recordingFolder = UserDefaults.standard
        .string(forKey: "recordingFolder")
        .map { URL(fileURLWithPath: $0, isDirectory: true) }
    private(set) var recordingMessage: String?
    private(set) var savedRecording: URL?

    /// Start the USB LiveView cast automatically when the app launches and the
    /// goggles are present (persisted; toggle in the sidebar).
    var autoStartOnLaunch: Bool {
        didSet { UserDefaults.standard.set(autoStartOnLaunch, forKey: Self.autoStartKey) }
    }
    private static let autoStartKey = "g3.preview.autoStartOnLaunch"
    @ObservationIgnored private var autoStartAttempted = false
    let videoLayer = CALayer()

    @ObservationIgnored private var receiver: Process?
    @ObservationIgnored private var decoder: Process?
    @ObservationIgnored private var activeDevice: USBGoggles?
    @ObservationIgnored private var lastVideoTime = ContinuousClock.now
    @ObservationIgnored var onRecordingSettled: (() -> Void)?
    private let logger = Logger(subsystem: "local.goggles3.toolkit", category: "Preview")
    private nonisolated static let width = 1920
    private nonisolated static let height = 1080
    private nonisolated static let bytesPerRow = width * 4
    private let recorder = VideoRecorder(width: width, height: height)
    let resolution = "\(PreviewModel.width) × \(PreviewModel.height)"

    var canStart: Bool {
        receiving && phase == .idle && recordingPhase == .idle && devices.count == 1 && devices.first?.inUseByAssistant == false
    }

    init() {
        videoLayer.contentsGravity = .resizeAspect
        autoStartOnLaunch = UserDefaults.standard.bool(forKey: Self.autoStartKey)
    }

    func clearNotice() { message = nil }

    /// Called from the main view's refresh loop; starts casting once after launch
    /// as soon as exactly one usable goggles device shows up.
    func maybeAutoStartOnLaunch() {
        if devices.isEmpty {
            // Allow a later replug to auto-start again.
            autoStartAttempted = false
            return
        }
        guard canStart, !mirror, autoStartOnLaunch, !autoStartAttempted else { return }
        guard devices.count == 1, devices.first?.inUseByAssistant == false else { return }
        autoStartAttempted = true
        logger.debug("auto-start: goggles present, starting LiveView cast")
        start()
    }

    func refresh(allowAutoStart: Bool = true) {
        if recordingPhase == .recording && recorder.hasFailed { stopRecording() }
        let connected = USBGoggles.connected()
        if connected != devices {
            devices = connected
            if phase == .idle { message = nil }
        }
        if allowAutoStart { maybeAutoStartOnLaunch() }
        guard phase == .connecting || phase == .playing, let activeDevice else { return }
        guard devices.count == 1, devices.first?.registryID == activeDevice.registryID else {
            stop(message: "USB 已断开。重新插入数据线后，可以再次开始投屏。")
            return
        }

        let inactivity = lastVideoTime.duration(to: .now)
        if phase == .connecting && inactivity > .seconds(12) {
            stop(message: "尚未收到可解码的画面。请打开眼镜的图传分享并确认有实时画面。")
        } else if phase == .playing && inactivity > .seconds(6) {
            stop(message: "画面已中断。请检查眼镜的图传分享与 USB 连接。")
        }
    }

    func start() {
        refresh(allowAutoStart: false)
        autoStartAttempted = true
        guard canStart, let device = devices.first else { return }

        guard let usbHelper = executable(mirror ? "goggles-mirror" : "g3-usb-receiver"),
              let videoHelper = executable("g3-video-decoder") else {
            message = "USB 接收或解码组件缺失。请打开完整的 Goggles3 Toolkit.app。"
            return
        }

        let process = Process()
        let decodeProcess = Process()
        let compressed = Pipe()
        let videoPipe = Pipe()
        process.executableURL = usbHelper
        process.arguments = mirror ? [goggles.rawValue] : ["--stream"]
        let errors = mirror ? Pipe() : nil
        if let errors { process.standardError = errors }
        process.standardOutput = compressed
        decodeProcess.executableURL = videoHelper
        // G3 LiveView uses gradual refresh and can begin without an IDR frame.
        decodeProcess.arguments = [
            "-hide_banner", "-loglevel", "error", "-nostdin",
            "-flags2", "+showall", "-threads", "2", "-probesize", "65536",
            "-analyzeduration", "0", "-f", mirror ? "mjpeg" : "h264", "-i", "pipe:0", "-an",
            "-vf", "scale=\(Self.width):\(Self.height)", "-pix_fmt", "bgra",
            "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1",
        ]
        decodeProcess.standardInput = compressed
        decodeProcess.standardOutput = videoPipe
        do {
            try decodeProcess.run()
            try process.run()
        } catch {
            try? compressed.fileHandleForWriting.close()
            if decodeProcess.isRunning { decodeProcess.terminate() }
            message = "无法启动 USB 投屏。\(error.localizedDescription)"
            return
        }
        try? compressed.fileHandleForWriting.close()
        try? videoPipe.fileHandleForWriting.close()
        receiver = process
        decoder = decodeProcess
        activeDevice = device
        lastVideoTime = .now
        fps = 0
        count = 0
        sampleDate = .now
        message = nil
        phase = .connecting
        logger.notice("Started the USB video receiver.")

        let (frames, output) = AsyncStream.makeStream(of: CGImage.self, bufferingPolicy: .bufferingNewest(1))
        Task { [weak self] in
            for await frame in frames {
                self?.display(frame, from: process)
            }
        }
        let readHandle = videoPipe.fileHandleForReading
        let recorder = self.recorder
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var reader = RawFrameReader(bytesPerFrame: Self.bytesPerRow * Self.height)
            var readFailed = false
            do {
                while true {
                    let hasData = try autoreleasepool {
                        guard let chunk = try readHandle.read(upToCount: 1024 * 1024), !chunk.isEmpty else {
                            return false
                        }
                        for frame in reader.receive(chunk) {
                            recorder.append(frame, at: CMClockGetTime(CMClockGetHostTimeClock()))
                            if let image = Self.makeImage(from: frame) { output.yield(image) }
                        }
                        return true
                    }
                    if !hasData { break }
                }
            } catch {
                readFailed = true
            }
            output.finish()
            try? readHandle.close()
            if process.isRunning { process.terminate() }
            if readFailed && decodeProcess.isRunning { decodeProcess.terminate() }
            process.waitUntilExit()
            decodeProcess.waitUntilExit()
            let usbStatus = process.terminationStatus
            let decoderStatus = decodeProcess.terminationStatus
            let pipeFailed = readFailed
            let detail = errors.map { String(decoding: $0.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self) }
            DispatchQueue.main.async { [weak self] in
                self?.finished(process, usbStatus: usbStatus, decoderStatus: decoderStatus, readFailed: pipeFailed, detail: detail)
            }
        }
    }

    func stop(message: String? = nil) {
        guard phase == .playing || phase == .connecting else { return }
        self.message = message
        phase = .stopping
        stopRecording()
        videoLayer.contents = nil
        if let receiver, receiver.isRunning { receiver.terminate() }
        if let decoder, decoder.isRunning { decoder.terminate() }
    }

    func chooseRecordingFolder(_ folder: URL) {
        guard recordingPhase == .idle else { return }
        recordingFolder = folder
        UserDefaults.standard.set(folder.path, forKey: "recordingFolder")
        recordingMessage = nil
    }

    func startRecording() {
        guard phase == .playing, recordingPhase == .idle, let recordingFolder else { return }
        do {
            try recorder.start(in: recordingFolder)
            recordingPhase = .recording
            recordingMessage = nil
        } catch {
            recordingMessage = "无法开始录制。\(error.localizedDescription)"
        }
    }

    func stopRecording() {
        guard recordingPhase == .recording else { return }
        recordingPhase = .saving
        recorder.finish { [weak self] result in
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                switch result {
                case .success(let file):
                    self.savedRecording = file
                    self.recordingMessage = nil
                case .failure(let error):
                    self.recordingMessage = error.localizedDescription
                }
                self.recordingPhase = .idle
                let completion = self.onRecordingSettled
                self.onRecordingSettled = nil
                completion?()
            }
        }
    }

    private func executable(_ name: String) -> URL? {
        guard let path = Bundle.main.executableURL?.deletingLastPathComponent().appendingPathComponent(name),
              FileManager.default.isExecutableFile(atPath: path.path) else { return nil }
        return path
    }

    private nonisolated static func makeImage(from frame: Data) -> CGImage? {
        guard let provider = CGDataProvider(data: frame as CFData) else { return nil }
        return CGImage(
            width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32,
            bytesPerRow: bytesPerRow, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipFirst.rawValue).union(.byteOrder32Little),
            provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent
        )
    }

    private func display(_ frame: CGImage, from process: Process) {
        guard receiver === process, phase == .connecting || phase == .playing else { return }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        videoLayer.contents = frame
        CATransaction.commit()
        lastVideoTime = .now
        count += 1
        let elapsed = sampleDate.duration(to: .now)
        if elapsed >= .seconds(1) {
            fps = Int((Double(count) / (Double(elapsed.components.seconds) + Double(elapsed.components.attoseconds) / 1e18)).rounded())
            count = 0
            sampleDate = .now
        }
        if phase == .connecting {
            phase = .playing
            logger.notice("Displaying the first USB frame (\(self.resolution, privacy: .public)).")
        }
    }

    private func finished(_ process: Process, usbStatus: Int32, decoderStatus: Int32, readFailed: Bool, detail: String?) {
        guard receiver === process else { return }
        stopRecording()
        if phase != .stopping {
            videoLayer.contents = nil
            if let detail, !detail.isEmpty {
                message = detail
            } else if mirror {
                message = "屏幕镜像已中断，请确认眼镜端的 AG3N 服务仍在运行。"
            } else if readFailed {
                message = "视频数据中断。请重新连接眼镜后重试。"
            } else {
                switch usbStatus {
                case 4: message = "USB 视频接口正在使用。请退出 DJI Assistant 2 或其他投屏工具。"
                case 5: message = "找不到 USB 视频接口。请检查数据线，并在眼镜里打开 OTG 有线连接 / Share Liveview。"
                case 6: message = "检测到多副眼镜。请保留一副连接后重试。"
                default:
                    message = decoderStatus != 0 && usbStatus == 0
                        ? "视频解码已停止。请重新开始投屏。"
                        : "USB 会话已结束。请检查眼镜的 OTG 有线连接和图传分享设置；如果 Mac 上出现了眼镜的可移动 SD 卡卷，说明眼镜在文件导出/存储模式，先在眼镜里退出该模式再投屏。"
                }
            }
        }
        logger.notice("USB receiver exited with \(usbStatus), decoder exited with \(decoderStatus).")
        receiver = nil
        decoder = nil
        activeDevice = nil
        phase = .idle
        onIdle?()
    }
}

import Darwin
import Foundation
import ScreenCaptureKit
import VideoToolbox

public enum Destination: Sendable {
    case wireless(Renderer)
    case usb(Goggles, adb: URL)

    var fps: Int {
        switch self { case .wireless: 30; case .usb: 60 }
    }
    var bitrate: Int {
        switch self { case .wireless: 8_000_000; case .usb: 16_000_000 }
    }
}

/// A share is one session. Only an explicit start captures the selected desktop.
/// A stop invalidates outstanding frames before releasing the socket.
public final class ScreenShare: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private let capture = DispatchQueue(label: "me.aerocrafter.screen", qos: .userInteractive)
    private var lastPixel: CVPixelBuffer? // capture queue only
    private var stopped = false
    private var prepared = false
    private var failure: Error?
    private var frames: Int = 0
    private var lastSent = ContinuousClock.now
    private var mux = TransportStream() // serialized encoder output
    private let destination: Destination

    public init(destination: Destination) { self.destination = destination }
    private var finished: Bool { lock.withLock { stopped } }

    public func stop() { lock.withLock { stopped = true } }

    private func fail(_ error: Error) {
        lock.withLock {
            if !stopped { failure = error }
            stopped = true
        }
    }

    public func stream(_ stream: SCStream, didStopWithError error: Error) { fail(error) }

    public func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sampleBuffer.isValid,
              let values = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false)
                as? [[SCStreamFrameInfo: Any]],
              let status = values.first?[.status] as? Int,
              let state = SCFrameStatus(rawValue: status) else { return }
        switch state {
        case .started, .complete: lastPixel = sampleBuffer.imageBuffer
        case .idle: break
        default: fail(LinkError("屏幕已停止输出。请检查显示器或解锁 Mac。"))
        }
    }

    /// ADB may accept the local TCP connection even when the remote port
    /// is closed. Check for EOF and drain Eyepiece feedback on every frame.
    private func transmit(_ frame: VideoFrame, to socket: LinkSocket) throws {
        guard !finished else { return }
        switch destination {
        case .usb(let model, _):
            var feedback = [UInt8](repeating: 0, count: 4096)
            let n = recv(socket.fd, &feedback, 4096, MSG_DONTWAIT)
            guard n > 0 || (n < 0 && (errno == EWOULDBLOCK || errno == EINTR)) else {
                throw LinkError("请先在 \(model.rawValue) 上启动 \(model.receiver) 接收端。")
            }
            try socket.sendAll(model.packet(frame))
        case .wireless:
            try socket.sendAll(mux.pack(frame))
        }
        lock.withLock {
            frames += 1
            lastSent = .now
        }
    }

    public func run(displayID: CGDirectDisplayID, progress: @escaping @Sendable (Int, Int) -> Void) async throws {
        do {
            switch destination {
            case .usb(let model, let adb):
                let forward = try USBForward(model, remote: model.port, adb: adb)
                defer { forward.remove() }
                guard !finished else { return }
                let socket = try LinkSocket()
                try socket.connectLocal(forward.port)
                try socket.sendAll(model.configuration(fps: destination.fps))
                try await share(displayID, socket, progress)
            case .wireless(let device):
                let origin = try LiveOrigin(peer: device.host)
                // Some renderers wait for the first video bytes before replying to Play.
                let control = Task {
                    do {
                        try await device.invoke("SetAVTransportURI", url: origin.url)
                        lock.withLock { prepared = true }
                        guard !finished else { return }
                        try await device.invoke("Play")
                    } catch { fail(error) }
                }
                defer {
                    control.cancel()
                    if lock.withLock({ prepared }) { Task { try? await device.invoke("Stop") } }
                }
                let socket = try await Task.detached { [self] in
                    try origin.acceptViewer { finished }
                }.value
                try await share(displayID, socket, progress)
            }
        } catch { fail(error) }
        if let error = lock.withLock({ failure }) { throw error }
    }

    private func share(_ displayID: CGDirectDisplayID, _ socket: LinkSocket,
                       _ progress: @escaping @Sendable (Int, Int) -> Void) async throws {
        guard !finished else { return }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let screen = content.displays.first(where: { $0.displayID == displayID }) else {
            throw LinkError("所选显示器已断开。")
        }
        let fps = destination.fps
        let config = SCStreamConfiguration()
        config.width = 1920
        config.height = 1080
        config.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
        config.queueDepth = 4
        config.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        config.scalesToFit = true
        config.preservesAspectRatio = true
        config.backgroundColor = CGColor.black
        config.capturesAudio = false
        config.showsCursor = true
        let filter = SCContentFilter(display: screen, excludingWindows: [])
        let stream = SCStream(filter: filter, configuration: config, delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: capture)
        let encoder = try ScreenEncoder(fps: fps, bitrate: destination.bitrate)
        guard !finished else { return }
        try await stream.startCapture()
        let start = DispatchTime.now().uptimeNanoseconds
        let timer = DispatchSource.makeTimerSource(queue: capture)
        timer.schedule(deadline: .now(), repeating: .nanoseconds(1_000_000_000 / fps))
        // Static desktops can stop producing samples. Repeat the last complete
        // image at the target rate so the decoder clock continues to advance.
        timer.setEventHandler { [weak self] in
            guard let self, !self.finished, let pixel = self.lastPixel else { return }
            let us = (DispatchTime.now().uptimeNanoseconds - start) / 1000
            encoder.encode(pixel, time: us) { [weak self] result in
                do { try self?.transmit(result.get(), to: socket) }
                catch { self?.fail(error) }
            }
        }
        lock.withLock { lastSent = .now }
        timer.resume()
        var previous = 0, lastReport = ContinuousClock.now
        while !finished && !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(100))
            let (count, last) = lock.withLock { (frames, lastSent) }
            if last.duration(to: .now) > .seconds(6) { fail(LinkError("屏幕没有输出新画面，请重新共享。")) }
            let elapsed = lastReport.duration(to: .now)
            if elapsed >= .seconds(1), count > 0 {
                let seconds = Double(elapsed.components.seconds) + Double(elapsed.components.attoseconds) / 1e18
                progress(count, Int((Double(count - previous) / seconds).rounded()))
                lastReport = .now
                previous = count
            }
        }
        stop()
        timer.cancel()
        shutdown(socket.fd, SHUT_RDWR)
        try? await stream.stopCapture()
        try? stream.removeStreamOutput(self, type: .screen)
        capture.sync { lastPixel = nil }
        encoder.flush()
    }
}

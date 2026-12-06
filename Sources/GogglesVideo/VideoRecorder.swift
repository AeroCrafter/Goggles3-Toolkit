import AVFoundation
import CoreMedia
import CoreVideo
import Foundation

public enum RecordingError: LocalizedError, Equatable, Sendable {
    case noFrames
    case failed(String)

    public var errorDescription: String? {
        switch self {
        case .noFrames: "录制期间没有收到视频帧。"
        case .failed(let message): message
        }
    }
}

public final class VideoRecorder: @unchecked Sendable {
    private let width: Int
    private let height: Int
    private let lock = NSLock()
    private var session: Session?

    public init(width: Int, height: Int) {
        self.width = width
        self.height = height
    }

    public func start(in directory: URL) throws {
        try lock.withLock {
            guard session == nil else { throw RecordingError.failed("已有录制正在进行。") }
            session = try Session(width: width, height: height, directory: directory)
        }
    }

    public var hasFailed: Bool {
        lock.withLock { session?.writer.status == .failed }
    }

    public func append(_ frame: Data, at timestamp: CMTime) {
        lock.withLock { session?.append(frame, at: timestamp) }
    }

    public func finish(completion: @escaping @Sendable (Result<URL, RecordingError>) -> Void) {
        let completed = lock.withLock {
            let current = session
            session = nil
            return current
        }
        guard let completed else {
            completion(.failure(.noFrames))
            return
        }
        completed.finish(completion: completion)
    }

    // A session is used under the recorder lock until it is detached for finalization.
    private final class Session: @unchecked Sendable {
        let writer: AVAssetWriter
        private let input: AVAssetWriterInput
        private let pixels: AVAssetWriterInputPixelBufferAdaptor
        private let width: Int
        private let height: Int
        private let output: URL
        private let partial: URL
        private var startedAt: CMTime?
        private var latestPTS: CMTime?

        init(width: Int, height: Int, directory: URL) throws {
            guard (try? directory.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true else {
                throw RecordingError.failed("保存文件夹已不可用。请选择其他文件夹。")
            }
            self.width = width
            self.height = height
            let clock = DateFormatter()
            clock.locale = Locale(identifier: "en_US_POSIX")
            clock.timeZone = .autoupdatingCurrent
            clock.dateFormat = "yyyy-MM-dd_HH-mm-ss"
            let timestamp = clock.string(from: .now)
            let id = UUID().uuidString
            output = directory.appendingPathComponent("G3-\(timestamp)-\(id.prefix(6)).mp4")
            partial = directory.appendingPathComponent(".g3-\(id).partial.mp4")
            writer = try AVAssetWriter(outputURL: partial, fileType: .mp4)
            writer.shouldOptimizeForNetworkUse = true
            input = AVAssetWriterInput(mediaType: .video, outputSettings: [
                AVVideoCodecKey: AVVideoCodecType.h264,
                AVVideoWidthKey: width,
                AVVideoHeightKey: height,
                AVVideoCompressionPropertiesKey: [
                    AVVideoAverageBitRateKey: 8_000_000,
                    AVVideoMaxKeyFrameIntervalKey: 60,
                ],
            ])
            input.expectsMediaDataInRealTime = true
            pixels = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
                kCVPixelBufferWidthKey as String: width,
                kCVPixelBufferHeightKey as String: height,
                kCVPixelBufferIOSurfacePropertiesKey as String: [:],
            ])
            guard writer.canAdd(input) else { throw RecordingError.failed("无法配置 H.264 录制。") }
            writer.add(input)
        }

        func append(_ frame: Data, at timestamp: CMTime) {
            let rowBytes = width * 4
            guard frame.count == rowBytes * height else { return }
            if writer.status == .unknown {
                guard writer.startWriting() else { return }
                writer.startSession(atSourceTime: .zero)
            }
            guard writer.status == .writing, input.isReadyForMoreMediaData,
                  let pool = pixels.pixelBufferPool else { return }

            let pts = CMTimeConvertScale(timestamp - (startedAt ?? timestamp), timescale: 60_000, method: .default)
            if let latestPTS, pts <= latestPTS { return }
            var buffer: CVPixelBuffer?
            guard CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, pool, &buffer) == kCVReturnSuccess,
                  let buffer, CVPixelBufferLockBaseAddress(buffer, []) == kCVReturnSuccess else { return }

            let didCopy = frame.withUnsafeBytes { source -> Bool in
                guard let bytes = source.baseAddress, let target = CVPixelBufferGetBaseAddress(buffer) else {
                    return false
                }
                let stride = CVPixelBufferGetBytesPerRow(buffer)
                if stride == rowBytes {
                    target.copyMemory(from: bytes, byteCount: frame.count)
                } else {
                    for row in 0..<height {
                        target.advanced(by: row * stride)
                            .copyMemory(from: bytes.advanced(by: row * rowBytes), byteCount: rowBytes)
                    }
                }
                return true
            }
            CVPixelBufferUnlockBaseAddress(buffer, [])
            if didCopy && pixels.append(buffer, withPresentationTime: pts) {
                if startedAt == nil { startedAt = timestamp }
                latestPTS = pts
            }
        }

        func finish(completion: @escaping @Sendable (Result<URL, RecordingError>) -> Void) {
            if writer.status == .unknown || (writer.status == .writing && latestPTS == nil) {
                if writer.status == .writing { writer.cancelWriting() }
                try? FileManager.default.removeItem(at: partial)
                completion(.failure(.noFrames))
                return
            }
            guard writer.status == .writing, let latestPTS else {
                completion(failure())
                return
            }

            writer.endSession(atSourceTime: latestPTS + CMTime(value: 1, timescale: 60))
            input.markAsFinished()
            writer.finishWriting { [self] in
                guard writer.status == .completed else {
                    completion(failure())
                    return
                }
                do {
                    try FileManager.default.moveItem(at: partial, to: output)
                    completion(.success(output))
                } catch {
                    try? FileManager.default.removeItem(at: partial)
                    completion(.failure(.failed(error.localizedDescription)))
                }
            }
        }

        private func failure() -> Result<URL, RecordingError> {
            try? FileManager.default.removeItem(at: partial)
            return .failure(.failed(writer.error?.localizedDescription ?? "录制文件保存失败。"))
        }
    }
}

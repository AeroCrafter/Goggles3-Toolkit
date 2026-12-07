// SPDX-License-Identifier: AGPL-3.0-or-later
// VideoToolbox benchmark worker. Build and invoke through bench-vt.py.

import CoreGraphics
import CoreMedia
import CoreVideo
import CryptoKit
import Foundation
import ScreenCaptureKit
import VideoToolbox

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data(("vtbench: " + message + "\n").utf8))
    exit(1)
}

func now() -> UInt64 { DispatchTime.now().uptimeNanoseconds }

let W = 1920, H = 1080
let MARGIN_X = 512, MARGIN_Y = 288
let TW = W + MARGIN_X, TH = H + MARGIN_Y

/// Smooth multi-octave value noise plus a UI-like grid; generated once from a fixed seed.
final class Texture {
    var y = [UInt8](repeating: 0, count: TW * TH)
    var uv = [UInt8](repeating: 128, count: TW * (TH / 2))   // interleaved CbCr, TW bytes per row = TW/2 pairs

    init(detail: Bool = false) {
        var state: UInt64 = detail ? 0x5EED_10E0_0002_0000 : 0x5EED_10E0_0001_0000
        func rnd() -> Double {               // xorshift64*, deterministic
            state ^= state >> 12; state ^= state << 25; state ^= state >> 27
            return Double((state &* 2685821657736338717) >> 11) / Double(1 << 53)
        }
        func lattice(_ cell: Int) -> (Int, Int, [Double]) {
            let gw = TW / cell + 2, gh = TH / cell + 2
            return (gw, gh, (0..<(gw * gh)).map { _ in rnd() })
        }
        // "detail": adds a 2-px octave so the scene is hard to compress (game-like foliage/noise).
        let octaves: [(Int, Double)] = detail ? [(160, 0.35), (10, 0.25), (2, 0.40)] : [(160, 0.50), (40, 0.30), (10, 0.20)]
        var acc = [Double](repeating: 0, count: TW * TH)
        for (cell, amp) in octaves {
            let (gw, _, g) = lattice(cell)
            for py in 0..<TH {
                let gy = py / cell, fy = Double(py % cell) / Double(cell)
                let sy = fy * fy * (3 - 2 * fy)
                for px in 0..<TW {
                    let gx = px / cell, fx = Double(px % cell) / Double(cell)
                    let sx = fx * fx * (3 - 2 * fx)
                    let a = g[gy * gw + gx], b = g[gy * gw + gx + 1]
                    let c = g[(gy + 1) * gw + gx], d = g[(gy + 1) * gw + gx + 1]
                    let v = (a + (b - a) * sx) * (1 - sy) + (c + (d - c) * sx) * sy
                    acc[py * TW + px] += amp * v
                }
            }
        }
        for py in 0..<TH {
            for px in 0..<TW {
                var v = 24.0 + 200.0 * acc[py * TW + px]
                if px % 96 < 2 || py % 96 < 2 { v = 230 }          // hard edges, UI-like
                y[py * TW + px] = UInt8(max(16, min(235, v)))
            }
        }
        for py in 0..<(TH / 2) {
            for px in 0..<(TW / 2) {
                let cb = 128.0 + 40.0 * sin(Double(px) / 97.0) * cos(Double(py) / 61.0)
                let cr = 128.0 + 40.0 * cos(Double(px) / 53.0 + Double(py) / 113.0)
                uv[py * TW + 2 * px] = UInt8(max(16, min(240, cb)))
                uv[py * TW + 2 * px + 1] = UInt8(max(16, min(240, cr)))
            }
        }
    }
}

/// Marker: 40 blocks of 32x32 luma at (0,16): 4 sync bits 1010, 32 bits of frame index (MSB first), 4 sync bits 0101.
let MARK_X = 0, MARK_Y = 16, MARK_B = 32, MARK_N = 40

func markerBits(_ index: UInt32) -> [Bool] {
    var b: [Bool] = [true, false, true, false]
    for k in (0..<32).reversed() { b.append((index >> UInt32(k)) & 1 == 1) }
    b += [false, true, false, true]
    return b
}

final class ContentSource {
    let tex: Texture
    let pool: CVPixelBufferPool
    let mode: String
    let reusesBuffer: Bool
    var staticBuffer: CVPixelBuffer?

    init(mode: String, validateIdentity: Bool) {
        self.mode = mode
        reusesBuffer = mode == "static" && !validateIdentity
        tex = Texture(detail: mode == "detail")
        let attrs: [CFString: Any] = [
            kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
            kCVPixelBufferWidthKey: W, kCVPixelBufferHeightKey: H,
            kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
        ]
        var p: CVPixelBufferPool?
        CVPixelBufferPoolCreate(nil, [kCVPixelBufferPoolMinimumBufferCountKey: 8] as CFDictionary, attrs as CFDictionary, &p)
        guard let pool = p else { fail("cannot create pixel buffer pool") }
        self.pool = pool
    }

    /// Static timing reuses frame 0. Static validation renders the same scene with a per-slot marker.
    func frame(_ i: Int) -> CVPixelBuffer {
        if let staticBuffer { return staticBuffer }
        var pbo: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, pool, &pbo)
        guard let pb = pbo else { fail("pixel buffer pool exhausted") }
        let n = mode == "static" ? 0 : i
        // pan: 8 px/frame horizontally, 2 px/frame vertically (even, chroma aligned)
        var ox = (n * 8) % MARGIN_X, oy = (n * 2) % MARGIN_Y
        var invert = false
        if mode == "cuts" {
            let scene = n / 30
            ox = (ox + scene * 178) % MARGIN_X & ~1
            oy = (oy + scene * 94) % MARGIN_Y & ~1
            invert = scene % 2 == 1
        }
        guard CVPixelBufferLockBaseAddress(pb, []) == kCVReturnSuccess else {
            fail("cannot lock synthetic pixel buffer")
        }
        let yBase = CVPixelBufferGetBaseAddressOfPlane(pb, 0)!.assumingMemoryBound(to: UInt8.self)
        let yStride = CVPixelBufferGetBytesPerRowOfPlane(pb, 0)
        let cBase = CVPixelBufferGetBaseAddressOfPlane(pb, 1)!.assumingMemoryBound(to: UInt8.self)
        let cStride = CVPixelBufferGetBytesPerRowOfPlane(pb, 1)
        tex.y.withUnsafeBufferPointer { src in
            for row in 0..<H {
                memcpy(yBase + row * yStride, src.baseAddress! + (row + oy) * TW + ox, W)
            }
        }
        tex.uv.withUnsafeBufferPointer { src in
            for row in 0..<(H / 2) {
                memcpy(cBase + row * cStride, src.baseAddress! + (row + oy / 2) * TW + ox, W)
            }
        }
        if invert {
            for row in 0..<H {
                let r = yBase + row * yStride
                for x in 0..<W { r[x] = 251 &- r[x] }
            }
        }
        // moving solid rectangle (high-contrast motion)
        let rx = (n * 13) % (W - 240), ry = 200 + Int(300 * (1 + sin(Double(n) / 23.0)) / 2)
        for row in ry..<(ry + 200) { memset(yBase + row * yStride + rx, 235, 240) }
        for row in (ry / 2)..<((ry + 200) / 2) {
            let r = cBase + row * cStride + rx
            for x in stride(from: 0, to: 240, by: 2) { r[x] = 90; r[x + 1] = 200 }
        }
        // frame-index marker
        let bits = markerBits(UInt32(truncatingIfNeeded: reusesBuffer ? 0 : i))
        for (k, bit) in bits.enumerated() {
            let v: Int32 = bit ? 235 : 16
            for row in MARK_Y..<(MARK_Y + MARK_B) {
                memset(yBase + row * yStride + MARK_X + k * MARK_B, v, MARK_B)
            }
            for row in (MARK_Y / 2)..<((MARK_Y + MARK_B) / 2) {
                memset(cBase + row * cStride + MARK_X + k * MARK_B, 128, MARK_B)
            }
        }
        CVPixelBufferUnlockBaseAddress(pb, [])
        // Attach BT.709 like a ScreenCaptureKit buffer configured with the 709 matrix.
        CVBufferSetAttachment(pb, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_709_2, .shouldPropagate)
        CVBufferSetAttachment(pb, kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_709_2, .shouldPropagate)
        CVBufferSetAttachment(pb, kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_ITU_R_709_2, .shouldPropagate)
        if reusesBuffer { staticBuffer = pb }
        return pb
    }
}

// MARK: - VideoToolbox session

struct Frame: Encodable {
    let slot: Int
    let submit: UInt64
    let source: String
    var callStatus: OSStatus = noErr
    var callbackStatus: OSStatus?
    var callback: UInt64?
    var dropped = false
    var bytes = 0
    var idr = false
    var sps = 0
    var pps = 0
    var inBandSPS = 0
    var inBandPPS = 0
}

struct Property: Encodable {
    let requested: String?
    let setStatus: OSStatus?
    let readStatus: OSStatus
    let value: String?
}

private struct AccessUnit {
    var data = Data()
    var idr = false
    var sps = 0
    var pps = 0
    var inBandSPS = 0
    var inBandPPS = 0
}

final class Encoder {
    let session: VTCompressionSession
    let fps: Int
    let stream: FileHandle?
    var properties: [String: Property] = [:]
    var setupStart: UInt64 = 0
    var setupEnd: UInt64 = 0
    private let lock = NSLock()
    private let outputLock = NSLock()
    private var streamHash = SHA256()
    private var frames: [Frame] = []
    private var outputError: String?

    init(fps: Int, bitrate: Int, lowLatency: Bool, stream: FileHandle?, frameBudget: Int) {
        self.fps = fps
        self.stream = stream
        frames.reserveCapacity(frameBudget)
        setupStart = now()
        let spec = lowLatency
            ? [kVTVideoEncoderSpecification_EnableLowLatencyRateControl: true] as CFDictionary
            : nil
        var session: VTCompressionSession?
        let status = VTCompressionSessionCreate(
            allocator: nil, width: Int32(W), height: Int32(H), codecType: kCMVideoCodecType_H264,
            encoderSpecification: spec, imageBufferAttributes: nil, compressedDataAllocator: nil,
            outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        guard status == noErr, let session else {
            fail("cannot create \(lowLatency ? "low-latency" : "normal") H.264 session (OSStatus \(status))")
        }
        self.session = session
        let settings: [(CFString, CFTypeRef, Bool)] = [
            (kVTCompressionPropertyKey_RealTime, kCFBooleanTrue, true),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse, true),
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel, true),
            (kVTCompressionPropertyKey_AverageBitRate, NSNumber(value: bitrate), true),
            (kVTCompressionPropertyKey_ExpectedFrameRate, NSNumber(value: fps), true),
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, NSNumber(value: fps), true),
            ("ReferenceBufferCount" as CFString, NSNumber(value: 1), false),
            (kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, NSNumber(value: 1), true),
            (kVTCompressionPropertyKey_MaxFrameDelayCount, NSNumber(value: 0), false),
        ]
        var setStatuses: [OSStatus] = []
        for (key, value, required) in settings {
            let status = VTSessionSetProperty(session, key: key, value: value)
            guard !required || status == noErr else { fail("encoder rejected \(key) (OSStatus \(status))") }
            setStatuses.append(status)
        }
        let prepared = VTCompressionSessionPrepareToEncodeFrames(session)
        setupEnd = now()
        guard prepared == noErr else { fail("encoder prepare failed (OSStatus \(prepared))") }
        for ((key, requested, _), status) in zip(settings, setStatuses) {
            read(key, requested: String(describing: requested), setStatus: status)
        }
        read("EncoderID" as CFString)
        read(kVTCompressionPropertyKey_UsingHardwareAcceleratedVideoEncoder)
    }

    private func read(_ key: CFString, requested: String? = nil, setStatus: OSStatus? = nil) {
        var value: CFTypeRef?
        let status = withUnsafeMutablePointer(to: &value) {
            VTSessionCopyProperty(session, key: key, allocator: nil, valueOut: UnsafeMutableRawPointer($0))
        }
        properties[key as String] = Property(requested: requested, setStatus: setStatus,
                                             readStatus: status, value: value.map { String(describing: $0) })
    }

    func encode(_ buffer: CVPixelBuffer, slot: Int, source: String) {
        let pts = CMClockGetTime(CMClockGetHostTimeClock())
        lock.lock()
        let index = frames.count
        let force = index % fps == 0
        let options = force ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
        frames.append(Frame(slot: slot, submit: now(), source: source))
        lock.unlock()
        var flags = VTEncodeInfoFlags()
        let status = VTCompressionSessionEncodeFrame(
            session, imageBuffer: buffer, presentationTimeStamp: pts, duration: .invalid,
            frameProperties: options, infoFlagsOut: &flags) { [weak self] status, flags, sample in
                self?.output(index, status, flags, sample)
            }
        lock.lock()
        frames[index].callStatus = status
        frames[index].dropped = frames[index].dropped || flags.contains(.frameDropped)
        lock.unlock()
    }

    private func output(_ index: Int, _ status: OSStatus, _ flags: VTEncodeInfoFlags, _ sample: CMSampleBuffer?) {
        let callback = now()
        var unit: AccessUnit?
        var failure: String?
        if status == noErr, let sample {
            // Serialize stream writes independently of the lock used by the pacing thread.
            outputLock.lock()
            do {
                let converted = try accessUnit(sample)
                if let stream {
                    try stream.write(contentsOf: converted.data)
                    streamHash.update(data: converted.data)
                }
                unit = converted
            } catch {
                failure = error.localizedDescription
            }
            outputLock.unlock()
        }
        lock.lock()
        defer { lock.unlock() }
        if frames[index].callback != nil {
            outputError = "duplicate encoder callback at slot \(frames[index].slot)"
            return
        }
        frames[index].callback = callback
        frames[index].callbackStatus = status
        frames[index].dropped = frames[index].dropped || flags.contains(.frameDropped) || (status == noErr && sample == nil)
        if let unit {
            frames[index].bytes = unit.data.count
            frames[index].idr = unit.idr
            frames[index].sps = unit.sps
            frames[index].pps = unit.pps
            frames[index].inBandSPS = unit.inBandSPS
            frames[index].inBandPPS = unit.inBandPPS
        }
        if let failure { outputError = failure }
    }

    // Keep the same byte accounting as the original comparison. Count native in-band
    // parameter sets separately from the Annex-B copy inserted on sync samples.
    private func accessUnit(_ sample: CMSampleBuffer) throws -> AccessUnit {
        struct InvalidSample: LocalizedError {
            var errorDescription: String? { "malformed VideoToolbox H.264 sample" }
        }
        guard let block = CMSampleBufferGetDataBuffer(sample),
              let format = CMSampleBufferGetFormatDescription(sample) else { throw InvalidSample() }
        var count = 0
        var headerLength: Int32 = 0
        let formatStatus = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
            format, parameterSetIndex: 0, parameterSetPointerOut: nil, parameterSetSizeOut: nil,
            parameterSetCountOut: &count, nalUnitHeaderLengthOut: &headerLength)
        guard formatStatus == noErr, [1, 2, 4].contains(headerLength) else { throw InvalidSample() }
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
            as? [[CFString: Any]]
        let sync = !(attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool ?? false)
        let length = CMBlockBufferGetDataLength(block)
        guard length > 0 else { throw InvalidSample() }
        var bytes = [UInt8](repeating: 0, count: length)
        guard CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: &bytes) == noErr else {
            throw InvalidSample()
        }
        let start: [UInt8] = [0, 0, 0, 1]
        var unit = AccessUnit(data: Data(start + [0x09, 0xF0]))
        unit.data.reserveCapacity(length + 128)
        if sync {
            for index in 0..<count {
                var pointer: UnsafePointer<UInt8>?
                var size = 0
                let status = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                    format, parameterSetIndex: index, parameterSetPointerOut: &pointer, parameterSetSizeOut: &size,
                    parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil)
                guard status == noErr, let pointer, size > 0 else { throw InvalidSample() }
                unit.data.append(contentsOf: start)
                unit.data.append(pointer, count: size)
                if pointer[0] & 31 == 7 { unit.sps += 1 }
                if pointer[0] & 31 == 8 { unit.pps += 1 }
            }
        }
        var offset = 0
        var slices = 0
        let width = Int(headerLength)
        while offset < length {
            guard width <= length - offset else { throw InvalidSample() }
            let size = bytes[offset..<(offset + width)].reduce(0) { ($0 << 8) | Int($1) }
            offset += width
            guard size > 0, size <= length - offset else { throw InvalidSample() }
            switch bytes[offset] & 31 {
            case 7: unit.inBandSPS += 1
            case 8: unit.inBandPPS += 1
            case 9: break
            default:
                let type = bytes[offset] & 31
                if type == 5 { unit.idr = true }
                if type == 1 || type == 5 { slices += 1 }
                unit.data.append(contentsOf: start)
                unit.data.append(contentsOf: bytes[offset..<(offset + size)])
            }
            offset += size
        }
        guard slices > 0 else { throw InvalidSample() }
        return unit
    }

    func finish() -> [Frame] {
        let status = VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid)
        VTCompressionSessionInvalidate(session)
        guard status == noErr else { fail("encoder drain failed (OSStatus \(status))") }
        if let outputError { fail(outputError) }
        return frames
    }

    // Read only after finish() has drained the output callbacks.
    func streamDigest() -> String? {
        guard stream != nil else { return nil }
        return streamHash.finalize().map { String(format: "%02x", $0) }.joined()
    }
}

// MARK: - input scheduling

struct SyntheticWindow {
    let start: UInt64
    let end: UInt64
    let late: Int
    let qos: String
}

func synthetic(_ encoder: Encoder, content: ContentSource, warmup: Int, total: Int) -> SyntheticWindow {
    let requested = qos_class_self()
    let qos = requested == QOS_CLASS_USER_INTERACTIVE ? "userInteractive" : "other(\(requested.rawValue))"
    var timebase = mach_timebase_info_data_t()
    mach_timebase_info(&timebase)
    let numerator = UInt64(timebase.numer), denominator = UInt64(timebase.denom)
    func wait(until deadline: UInt64) {
        let ticks = deadline / numerator * denominator + deadline % numerator * denominator / numerator
        while now() < deadline { mach_wait_until(ticks) }
    }
    let start = now() + 20_000_000
    func deadline(_ index: Int) -> UInt64 { start + UInt64(index) * 1_000_000_000 / UInt64(encoder.fps) }
    var late = 0
    var alreadySubmitted = false
    for slot in 0..<total {
        wait(until: deadline(slot))
        let woke = now()
        if woke >= deadline(slot + 1) { continue }
        if slot >= warmup, woke > (deadline(slot) + deadline(slot + 1)) / 2 { late += 1 }
        autoreleasepool {
            let buffer = content.frame(slot)
            encoder.encode(buffer, slot: slot, source: content.reusesBuffer && alreadySubmitted ? "repeat" : "synthetic")
            alreadySubmitted = true
        }
    }
    wait(until: deadline(total))
    return SyntheticWindow(start: deadline(warmup), end: deadline(total), late: late, qos: qos)
}

final class DisplayCapture: NSObject, SCStreamOutput, SCStreamDelegate {
    let queue = DispatchQueue(label: "vtbench.display", qos: .userInteractive)
    let encoder: Encoder
    let warmup: Int
    let total: Int
    var start: UInt64 = 0
    var end: UInt64 = 0
    var statuses: [String: Int] = [:]
    var dimensions: [Int] = []
    var displayHz: Double = 0
    private var submitted = 0
    private var failure: String?
    private var finished = false
    private var completion: CheckedContinuation<String?, Never>?
    private var previous: CVPixelBuffer?
    private var previousTime: UInt64 = 0

    init(encoder: Encoder, warmup: Int, total: Int) {
        self.encoder = encoder
        self.warmup = warmup
        self.total = total
    }

    func run(display index: Int) async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        let displays = content.displays.sorted { $0.displayID < $1.displayID }
        guard displays.indices.contains(index) else { fail("display index \(index) is unavailable (\(displays.count) displays)") }
        let display = displays[index]
        dimensions = [display.width, display.height]
        displayHz = CGDisplayCopyDisplayMode(display.displayID)?.refreshRate ?? 0
        let config = SCStreamConfiguration()
        config.width = W
        config.height = H
        config.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(encoder.fps))
        config.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        config.colorMatrix = CGDisplayStream.yCbCrMatrix_ITU_R_709_2
        config.queueDepth = 3
        config.showsCursor = true
        config.scalesToFit = true
        let stream = SCStream(filter: SCContentFilter(display: display, excludingWindows: []),
                              configuration: config, delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        try await stream.startCapture()
        let interval = 1.0 / Double(encoder.fps)
        let deadline = DispatchTime.now() + Double(total) / Double(encoder.fps) * 3 + 10
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + interval, repeating: interval, leeway: .microseconds(500))
        timer.setEventHandler { [weak self] in
            guard let self, !self.finished else { return }
            if DispatchTime.now() >= deadline {
                self.finish("display capture timed out before reaching the requested frame budget")
            } else if let previous = self.previous, now() - self.previousTime >= UInt64(2 * interval * 1e9) {
                self.submit(previous, source: "repeat")
            }
        }
        timer.resume()
        let error = await withCheckedContinuation { continuation in
            queue.async {
                if self.finished {
                    continuation.resume(returning: self.failure)
                } else {
                    self.completion = continuation
                }
            }
        }
        timer.cancel()
        if let error {
            try? await stream.stopCapture()
            fail(error)
        }
        try await stream.stopCapture()
    }

    private func finish(_ error: String? = nil) {
        guard !finished else { return }
        finished = true
        failure = error
        end = now()
        previous = nil
        completion?.resume(returning: error)
        completion = nil
    }

    private func submit(_ buffer: CVPixelBuffer, source: String) {
        guard !finished else { return }
        if submitted == warmup { start = now() }
        previousTime = now()
        encoder.encode(buffer, slot: submitted, source: source)
        submitted += 1
        if submitted == total { finish() }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, !finished else { return }
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
            as? [[SCStreamFrameInfo: Any]]
        let status = (attachments?.first?[.status] as? Int).flatMap(SCFrameStatus.init(rawValue:))
        let buffer = sample.isValid ? CMSampleBufferGetImageBuffer(sample) : nil
        let name: String
        if !sample.isValid {
            name = "invalid"
        } else {
            switch status {
            case .complete: name = buffer == nil ? "invalid" : "complete"
            case .idle: name = "idle"
            case .blank: name = "blank"
            case .suspended: name = "suspended"
            case .started: name = "started"
            case .stopped: name = "stopped"
            default: name = "unknown"
            }
        }
        guard name == "complete", let buffer else {
            if submitted >= warmup { statuses[name, default: 0] += 1 }
            return
        }
        previous = buffer
        submit(buffer, source: "display")
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        queue.async {
            self.finish("ScreenCaptureKit stopped: \(error.localizedDescription)")
        }
    }
}

struct Run: Encodable {
    let setupStart: UInt64
    let setupEnd: UInt64
    let start: UInt64
    let end: UInt64
    let late: Int?
    let pacingQoS: String?
    let displayStatuses: [String: Int]?
    let displayDimensions: [Int]?
    let nominalDisplayHz: Double?
    let streamSHA256: String?
    let properties: [String: Property]
    let frames: [Frame]
}

func run() async throws {
    // Internal worker protocol. The Python driver validates all user arguments.
    let args = Array(ProcessInfo.processInfo.arguments.dropFirst())
    guard args.count == 8, let fps = Int(args[0]), [50, 60, 100].contains(fps),
          let bitrate = Int(args[1]), bitrate > 0, let warmup = Int(args[2]), warmup >= 0,
          let measured = Int(args[3]), measured > 0, warmup <= 60_000, measured <= 60_000,
          ["normal", "low-latency"].contains(args[4]), ["moving", "static", "cuts", "detail", "display"].contains(args[5]),
          let display = Int(args[6]), display >= 0 else { fail("invalid worker arguments; use bench-vt.py") }
    let isDisplay = args[5] == "display"
    if isDisplay, !CGPreflightScreenCaptureAccess() {
        fail("Screen Recording permission is unavailable; grant it to your terminal in System Settings and relaunch it")
    }
    let content = isDisplay ? nil : ContentSource(mode: args[5], validateIdentity: !args[7].isEmpty)
    let output = args[7].isEmpty ? nil : try FileHandle(forWritingTo: URL(fileURLWithPath: args[7]))
    let total = warmup + measured
    let encoder = Encoder(fps: fps, bitrate: bitrate, lowLatency: args[4] == "low-latency",
                          stream: output, frameBudget: total)
    let start: UInt64, end: UInt64
    var late: Int?
    var pacingQoS: String?
    var capture: DisplayCapture?
    if let content {
        let result = await withCheckedContinuation { continuation in
            let thread = Thread {
                continuation.resume(returning: synthetic(encoder, content: content, warmup: warmup, total: total))
            }
            thread.qualityOfService = .userInteractive
            thread.start()
        }
        (start, end) = (result.start, result.end)
        late = result.late
        pacingQoS = result.qos
    } else {
        let source = DisplayCapture(encoder: encoder, warmup: warmup, total: total)
        do { try await source.run(display: display) }
        catch { fail("cannot run ScreenCaptureKit: \(error.localizedDescription)") }
        start = source.start
        end = source.end
        capture = source
    }
    let frames = encoder.finish()
    try output?.close()
    let result = Run(setupStart: encoder.setupStart, setupEnd: encoder.setupEnd, start: start, end: end,
                     late: late, pacingQoS: pacingQoS, displayStatuses: capture?.statuses,
                     displayDimensions: capture?.dimensions,
                     nominalDisplayHz: capture?.displayHz, streamSHA256: encoder.streamDigest(),
                     properties: encoder.properties, frames: frames)
    FileHandle.standardOutput.write(try JSONEncoder().encode(result))
}

do { try await run() }
catch { fail(error.localizedDescription) }

import CoreMedia
import VideoToolbox
import Foundation

struct VideoFrame {
    let bytes: Data
    let key: Bool
    let microseconds: UInt64

    // VideoToolbox emits AVCC. The two USB receivers and MPEG-TS expect
    // one Annex B access unit, with parameter sets repeated on IDR frames.
    init(sample: CMSampleBuffer, microseconds: UInt64) throws {
        let invalid = LinkError("无法读取 H.264 编码帧。")
        guard let format = sample.formatDescription, let block = sample.dataBuffer else { throw invalid }
        let flags = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
            as? [[String: Any]]
        key = flags?.first?[kCMSampleAttachmentKey_NotSync as String] as? Bool != true
        self.microseconds = microseconds
        var result = Data([0, 0, 0, 1, 9, 0xf0])
        var count = 0, headerBytes: Int32 = 0
        guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: 0,
            parameterSetPointerOut: nil, parameterSetSizeOut: nil, parameterSetCountOut: &count,
            nalUnitHeaderLengthOut: &headerBytes) == noErr, headerBytes == 4 else { throw invalid }
        if key {
            for i in 0..<count {
                var ptr: UnsafePointer<UInt8>?, n = 0
                guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: i,
                    parameterSetPointerOut: &ptr, parameterSetSizeOut: &n, parameterSetCountOut: nil,
                    nalUnitHeaderLengthOut: nil) == noErr, let ptr else { throw invalid }
                result.append(contentsOf: [0, 0, 0, 1])
                result.append(ptr, count: n)
            }
        }
        var avcc = Data(count: CMBlockBufferGetDataLength(block))
        guard !avcc.isEmpty, avcc.withUnsafeMutableBytes({ raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: raw.count, destination: raw.baseAddress!)
        }) == noErr else { throw invalid }
        var i = 0
        while i < avcc.count {
            guard avcc.count - i >= 4 else { throw invalid }
            let n = avcc.withUnsafeBytes { Int(UInt32(bigEndian: $0.loadUnaligned(fromByteOffset: i, as: UInt32.self))) }
            i += 4
            guard n > 0, n <= avcc.count - i else { throw invalid }
            result.append(contentsOf: [0, 0, 0, 1])
            result.append(avcc[i..<i+n])
            i += n
        }
        bytes = result
    }

    init(bytes: Data, key: Bool, microseconds: UInt64) {
        self.bytes = bytes
        self.key = key
        self.microseconds = microseconds
    }
}

final class ScreenEncoder {
    let fps: Int
    private let session: VTCompressionSession
    private let slots = DispatchSemaphore(value: 3)

    init(fps: Int, bitrate: Int) throws {
        self.fps = fps
        var result: VTCompressionSession?
        let error = LinkError("无法创建实时 H.264 编码器。")
        guard VTCompressionSessionCreate(allocator: nil, width: 1920, height: 1080,
            codecType: kCMVideoCodecType_H264, encoderSpecification: nil,
            imageBufferAttributes: nil, compressedDataAllocator: nil,
            outputCallback: nil, refcon: nil, compressionSessionOut: &result) == noErr,
            let result else { throw error }
        session = result
        let properties: [CFString: Any] = [
            kVTCompressionPropertyKey_ProfileLevel: kVTProfileLevel_H264_Main_AutoLevel,
            kVTCompressionPropertyKey_RealTime: true,
            kVTCompressionPropertyKey_AllowFrameReordering: false,
            kVTCompressionPropertyKey_MaxKeyFrameInterval: fps,
            kVTCompressionPropertyKey_ExpectedFrameRate: fps,
            kVTCompressionPropertyKey_AverageBitRate: bitrate
        ]
        guard VTSessionSetProperties(result, propertyDictionary: properties as CFDictionary) == noErr,
              VTCompressionSessionPrepareToEncodeFrames(result) == noErr else { throw error }
    }

    func encode(_ pixelBuffer: CVPixelBuffer, time: UInt64, output: @escaping (Result<VideoFrame, Error>) -> Void) {
        // Bound the number of frames retained when the receiver slows down.
        guard slots.wait(timeout: .now()) == .success else { return }
        let slots = self.slots
        let status = VTCompressionSessionEncodeFrame(session, imageBuffer: pixelBuffer,
            presentationTimeStamp: CMTime(value: Int64(time), timescale: 1_000_000),
            duration: CMTime(value: 1, timescale: Int32(fps)), frameProperties: nil, infoFlagsOut: nil
        ) { status, flags, sample in
            defer { slots.signal() }
            guard !flags.contains(.frameDropped) else { return }
            guard status == noErr, let sample else {
                output(.failure(LinkError("视频编码中断。")))
                return
            }
            output(Result { try VideoFrame(sample: sample, microseconds: time) })
        }
        if status != noErr {
            slots.signal()
            output(.failure(LinkError("无法编码屏幕画面。")))
        }
    }

    func flush() { VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid) }
    deinit { VTCompressionSessionInvalidate(session) }
}

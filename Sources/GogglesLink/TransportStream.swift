import Foundation

/// Single-program MPEG-TS, one H.264 video PID. Repeat the service tables
/// with every keyframe so a renderer can acquire a stream already in progress.
struct TransportStream {
    private var tableCounter: UInt8 = 0
    private var videoCounter: UInt8 = 0
    private static let pat = section([0, 0xb0, 13, 0, 1, 0xc1, 0, 0, 0, 1, 0xf0, 0])
    private static let pmt = section([2, 0xb0, 18, 0, 1, 0xc1, 0, 0, 0xe1, 0, 0xf0, 0,
                                      0x1b, 0xe1, 0, 0xf0, 0])

    private static func section(_ bytes: [UInt8]) -> Data {
        var crc = UInt32.max
        for byte in bytes {
            crc ^= UInt32(byte) << 24
            for _ in 0..<8 { crc = (crc << 1) ^ (crc & 0x80000000 == 0 ? 0 : 0x04c11db7) }
        }
        var result = Data([0] + bytes)
        withUnsafeBytes(of: crc.bigEndian) { result.append(contentsOf: $0) }
        result.append(Data(repeating: 0xff, count: 184 - result.count))
        return result
    }

    mutating func pack(_ frame: VideoFrame) -> Data {
        let pcr = frame.microseconds * 9 / 100
        let pts = pcr + 9000 // 100 ms decode lead, in the MPEG 90 kHz time base
        func byte(_ bits: UInt64) -> UInt8 { UInt8(truncatingIfNeeded: bits) }
        var pes = Data([0, 0, 1, 0xe0, 0, 0, 0x84, 0x80, 5,
                        0x21 | byte(pts >> 29) & 0x0e, byte(pts >> 22), byte(pts >> 14) | 1,
                        byte(pts >> 7), byte(pts << 1) | 1])
        pes.append(frame.bytes)
        var result = Data(capacity: pes.count * 188 / 184 + 752)
        if frame.key {
            for (pid, table) in [(UInt8(0), Self.pat), (0x10, Self.pmt)] {
                result.append(contentsOf: [0x47, 0x40 | pid, 0, 0x10 | tableCounter])
                result.append(table)
            }
            tableCounter = (tableCounter + 1) & 15
        }

        var offset = 0
        while offset < pes.count {
            let first = offset == 0
            let n = min(first ? 176 : 184, pes.count - offset)
            let padding = 184 - n
            result.append(contentsOf: [0x47, first ? 0x41 : 1, 0,
                                       (padding == 0 ? 0x10 : 0x30) | videoCounter])
            videoCounter = (videoCounter + 1) & 15
            if padding > 0 { result.append(UInt8(padding - 1)) }
            if padding > 1 {
                if first {
                    result.append(contentsOf: [frame.key ? 0x50 : 0x10, byte(pcr >> 25), byte(pcr >> 17),
                                               byte(pcr >> 9), byte(pcr >> 1), byte(pcr << 7) | 0x7e, 0])
                } else {
                    result.append(0)
                }
                result.append(Data(repeating: 0xff, count: padding - (first ? 8 : 2)))
            }
            result.append(pes[offset..<offset+n])
            offset += n
        }
        return result
    }
}

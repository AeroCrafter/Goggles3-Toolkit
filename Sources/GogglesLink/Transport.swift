import Foundation
import Darwin

public struct LinkError: LocalizedError, Equatable {
    public let message: String
    public init(_ message: String) { self.message = message }
    public var errorDescription: String? { message }
}

public enum Goggles: String, CaseIterable, Sendable {
    case g3 = "Goggles 3"
    case n3 = "Goggles N3"

    var product: String { self == .g3 ? "e3t_zv902" : "e3t_zv300" }
    var port: UInt16 { self == .g3 ? 42420 : 5572 }
    public var receiver: String { self == .g3 ? "Eyepiece" : "OpenN3Display" }

    // A USB vendor/product pair alone cannot distinguish G3 from N3.
    public func transport(in listing: String) throws -> String {
        let rows = listing.split(separator: "\n").map { $0.split(whereSeparator: \.isWhitespace) }
            .filter { $0.count > 1 && $0[1] == "device" }
        guard rows.count == 1, let row = rows.first else {
            throw LinkError(rows.isEmpty ? "未发现已授权的 ADB 眼镜。请检查 USB 和眼镜端组件。" : "请只连接一台 ADB 设备。")
        }
        guard row.contains("product:\(product)"), row.contains(where: { $0.hasPrefix("usb:") }),
              let token = row.first(where: { $0.hasPrefix("transport_id:") }),
              let id = UInt64(token.dropFirst("transport_id:".count)), id > 0 else {
            throw LinkError("未能确认 USB 设备是 \(rawValue)。请检查机型和连接方式。")
        }
        return String(id)
    }

    func configuration(fps: Int) -> Data {
        guard self == .g3 else { return Data() }
        return Data([0x45, 0x50, 4, 0, 8, 0, 0, 0, 128, 7, 56, 4, 0, UInt8(fps), 0, 0])
    }

    func packet(_ frame: VideoFrame) throws -> Data {
        let n = frame.bytes.count
        guard n > 0, n <= (self == .n3 ? 1_048_576 : 4_194_304 - 12) else {
            throw LinkError("视频帧超出接收端限制，请降低码率后重试。")
        }
        var data = Data(capacity: n + 20)
        switch self {
        case .n3:
            data.appendLE(UInt32(n))
        case .g3:
            data.append(contentsOf: [0x45, 0x50, 1, frame.key ? 1 : 0])
            data.appendLE(UInt32(n + 12))
            data.appendLE(frame.microseconds)
            data.appendLE(UInt32(0))
        }
        data.append(frame.bytes)
        return data
    }
}

extension Data {
    mutating func appendLE<T: FixedWidthInteger>(_ number: T) {
        Swift.withUnsafeBytes(of: number.littleEndian) { append(contentsOf: $0) }
    }
}

/// Own only the ephemeral local forward created for this USB transport.
final class USBForward {
    private let tool: URL
    private let id: String
    let port: UInt16

    init(_ model: Goggles, remote: UInt16, adb: URL) throws {
        let listing = try Self.call(adb, ["devices", "-l"])
        tool = adb
        id = try model.transport(in: listing)
        let value = try Self.call(adb, ["-t", id, "forward", "tcp:0", "tcp:\(remote)"])
        guard let port = UInt16(value), port > 0 else { throw LinkError("无法分配 USB 投屏端口。") }
        self.port = port
    }

    func remove() {
        _ = try? Self.call(tool, ["-t", id, "forward", "--remove", "tcp:\(port)"])
    }

    private static func call(_ tool: URL, _ args: [String]) throws -> String {
        let process = Process(), output = Pipe()
        process.executableURL = tool
        process.arguments = args
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        let timeout = DispatchWorkItem { if process.isRunning { process.terminate() } }
        DispatchQueue.global().asyncAfter(deadline: .now() + 6, execute: timeout)
        defer { timeout.cancel() }
        let bytes = try output.fileHandleForReading.readToEnd() ?? Data()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw LinkError("USB 转发失败，请确认眼镜仍在线。") }
        return String(decoding: bytes, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

func ipv4(_ host: String, _ port: UInt16) -> sockaddr_in {
    var addr = sockaddr_in()
    addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    addr.sin_family = sa_family_t(AF_INET)
    addr.sin_port = port.bigEndian
    inet_pton(AF_INET, host, &addr.sin_addr)
    return addr
}

func address<T>(_ addr: inout sockaddr_in, _ action: (UnsafeMutablePointer<sockaddr>, socklen_t) -> T) -> T {
    withUnsafeMutablePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            action($0, socklen_t(MemoryLayout<sockaddr_in>.size))
        }
    }
}

final class LinkSocket: Sendable {
    let fd: Int32
    init(fd: Int32 = socket(AF_INET, SOCK_STREAM, 0)) throws {
        guard fd >= 0 else { throw LinkError("无法创建视频连接。") }
        self.fd = fd
        var one: Int32 = 1, timeout = timeval(tv_sec: 2, tv_usec: 0)
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, 4)
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, 4)
        for opt in [SO_RCVTIMEO, SO_SNDTIMEO] {
            setsockopt(fd, SOL_SOCKET, opt, &timeout, socklen_t(MemoryLayout.size(ofValue: timeout)))
        }
    }
    deinit { close(fd) }

    func connectLocal(_ port: UInt16) throws {
        var target = ipv4("127.0.0.1", port)
        guard address(&target, { connect(fd, $0, $1) }) == 0 else { throw LinkError("无法连接眼镜端服务。") }
    }

    func sendAll(_ bytes: Data) throws {
        try bytes.withUnsafeBytes { raw in
            var sent = 0
            while sent < raw.count {
                let n = send(fd, raw.baseAddress!.advanced(by: sent), raw.count - sent, 0)
                if n < 0 && errno == EINTR { continue }
                guard n > 0 else { throw LinkError("接收端已断开或没有响应。") }
                sent += n
            }
        }
    }

    func read(_ count: Int) throws -> Data {
        var data = Data(count: count)
        try data.withUnsafeMutableBytes { raw in
            var offset = 0
            while offset < count {
                let n = recv(fd, raw.baseAddress!.advanced(by: offset), count - offset, 0)
                if n < 0 && errno == EINTR { continue }
                guard n > 0 else { throw LinkError("眼镜端画面服务未启动或已中断。") }
                offset += n
            }
        }
        return data
    }
}

public enum ScreenMirror {
    // AnalG3N/djAI live screen mirror. Full resolution, 30 fps, JPEG quality 84.
    static let request = Data([65, 71, 51, 78, 0, 0, 30, 0, 84, 0, 0, 0])
    static func length(_ header: Data) throws -> Int {
        guard header.count == 32, header.prefix(4) == request.prefix(4) else {
            throw LinkError("AG3N 帧头无效。")
        }
        func field(_ offset: Int) -> UInt32 {
            header.withUnsafeBytes { UInt32(littleEndian: $0.loadUnaligned(fromByteOffset: offset, as: UInt32.self)) }
        }
        guard (1...1920).contains(field(8)), (1...1080).contains(field(12)),
              (1...4_194_304).contains(field(16)) else { throw LinkError("AG3N 帧尺寸无效。") }
        return Int(field(16))
    }

    public static func run(_ model: Goggles, adb: URL, stopped: () -> Bool, output: (Data) throws -> Void) throws {
        let forward = try USBForward(model, remote: 5900, adb: adb)
        defer { forward.remove() }
        let socket = try LinkSocket()
        try socket.connectLocal(forward.port)
        try socket.sendAll(request)
        while !stopped() {
            let size = try length(socket.read(32))
            let jpeg = try socket.read(size)
            guard jpeg.starts(with: [0xff, 0xd8]) else { throw LinkError("无效的镜像画面。") }
            try output(jpeg)
        }
    }
}

import XCTest
import CoreVideo
import Foundation
@testable import GogglesLink

final class GogglesLinkTests: XCTestCase {
    func testRequireExactWiredModelAndOneDevice() throws {
        let g3 = "test device usb:1-1 product:e3t_zv902 transport_id:37"
        let n3 = "test device usb:1-2 product:e3t_zv300 transport_id:19"
        XCTAssertEqual(try Goggles.g3.transport(in: g3), "37")
        XCTAssertEqual(try Goggles.n3.transport(in: n3), "19")
        for invalid in [n3, g3 + "\n" + n3, g3 + "\nphone device", "x offline", "",
                        g3.replacingOccurrences(of: "usb:", with: "wifi:"),
                        g3.replacingOccurrences(of: "zv902", with: "zv902b")] {
            XCTAssertThrowsError(try Goggles.g3.transport(in: invalid))
        }
    }

    func testScreenMirrorValidatesSizeAndMagic() throws {
        var header = Data([65, 71, 51, 78])
        for value: UInt32 in [7, 1920, 1080, 150_000, 0, 0, 0] { header.appendLE(value) }
        XCTAssertEqual(try ScreenMirror.length(header), 150_000)
        XCTAssertThrowsError(try ScreenMirror.length(header.dropFirst()))
        header[19] = 1
        XCTAssertThrowsError(try ScreenMirror.length(header))
        header[19] = 0
        header[0] = 0
        XCTAssertThrowsError(try ScreenMirror.length(header))
    }

    func testFrameLayout() throws {
        let frame = VideoFrame(bytes: Data([0,0,1,0x65,8]), key: true, microseconds: 0x1234)
        XCTAssertEqual(try Goggles.n3.packet(frame), Data([5,0,0,0]) + frame.bytes)
        XCTAssertEqual(Goggles.g3.configuration(fps: 60),
                       Data([69,80,4,0,8,0,0,0,128,7,56,4,0,60,0,0]))
        XCTAssertEqual(try Goggles.g3.packet(frame),
                       Data([69,80,1,1,17,0,0,0,0x34,0x12,0,0,0,0,0,0,0,0,0,0]) + frame.bytes)
        let oversized = VideoFrame(bytes: Data(count: 1_048_577), key: true, microseconds: 0)
        XCTAssertThrowsError(try Goggles.n3.packet(oversized))
    }

    func testRendererStaysOnRespondingHost() throws {
        let response = "HTTP/1.1 200 OK\r\nLOCATION: http://192.168.1.12:9191/path/device.xml\r\n"
        XCTAssertNil(Renderer.location(response, from: "192.168.1.13"))
        let url = try XCTUnwrap(Renderer.location(response, from: "192.168.1.12"))
        let xml = """
        <root xmlns="urn:schemas-upnp-org:device-1-0"><device><friendlyName>Goggles 3</friendlyName>
        <serviceList><service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>
        <controlURL>cast</controlURL></service></serviceList></device></root>
        """
        let device = try XCTUnwrap(Renderer.parse(Data(xml.utf8), at: url))
        XCTAssertEqual(device.name, "Goggles 3")
        XCTAssertEqual(device.control.absoluteString, "http://192.168.1.12:9191/path/cast")
        let foreign = xml.replacingOccurrences(of: ">cast<", with: ">http://10.0.0.1/cast<")
        XCTAssertNil(Renderer.parse(Data(foreign.utf8), at: url))
        XCTAssertNil(Renderer.parse(Data(("<!DOCTYPE root>" + xml).utf8), at: url))
    }

    func testLiveOriginAcceptsOnlyCurrentPathAndStreams() async throws {
        let origin = try LiveOrigin(peer: "127.0.0.1")
        let viewer = Task.detached { try origin.acceptViewer { false } }
        let port = UInt16(try XCTUnwrap(origin.url.port))
        let invalid = try LinkSocket()
        try invalid.connectLocal(port)
        try invalid.sendAll(Data("GET /wrong HTTP/1.0\r\n\r\n".utf8))
        XCTAssertThrowsError(try invalid.read(1))
        let client = try LinkSocket()
        try client.connectLocal(port)
        try client.sendAll(Data("GET \(origin.url.path) HTTP/1.1\r\nHost: localhost\r\n\r\n".utf8))
        let accepted = try await viewer.value
        var header = Data()
        while !header.suffix(4).elementsEqual([13,10,13,10]) { header.append(try client.read(1)) }
        XCTAssertTrue(String(decoding: header, as: UTF8.self).contains("video/mp2t"))
        try accepted.sendAll(Data([0x47, 1, 2, 3]))
        XCTAssertEqual(try client.read(4), Data([0x47, 1, 2, 3]))
    }

    func testMPEGPacketBoundaries() {
        var mux = TransportStream()
        for size in 1...512 {
            let packed = mux.pack(VideoFrame(bytes: Data(count: size), key: true, microseconds: 0))
            XCTAssertEqual(packed.count % 188, 0)
            for i in stride(from: 0, to: packed.count, by: 188) { XCTAssertEqual(packed[i], 0x47) }
        }
    }

    func testNativeVideoPipeline() throws {
        var image: CVPixelBuffer?
        let code = CVPixelBufferCreate(nil, 1920, 1080, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                                       [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &image)
        XCTAssertEqual(code, 0)
        let pixel = try XCTUnwrap(image)
        CVPixelBufferLockBaseAddress(pixel, [])
        for plane in 0..<2 {
            memset(CVPixelBufferGetBaseAddressOfPlane(pixel, plane), plane == 0 ? 92 : 128,
                   CVPixelBufferGetHeightOfPlane(pixel, plane) * CVPixelBufferGetBytesPerRowOfPlane(pixel, plane))
        }
        CVPixelBufferUnlockBaseAddress(pixel, [])
        let encoder = try ScreenEncoder(fps: 30, bitrate: 8_000_000)
        var mux = TransportStream(), stream = Data(), count = 0
        for index in 0..<32 {
            encoder.encode(pixel, time: UInt64(index * 1_000_000 / 30)) { result in
                do {
                    let frame = try result.get()
                    if count == 0 { XCTAssertTrue(frame.key) }
                    XCTAssertTrue(frame.bytes.starts(with: [0,0,0,1,9]))
                    stream.append(mux.pack(frame))
                    count += 1
                } catch { XCTFail(error.localizedDescription) }
            }
            encoder.flush()
        }
        XCTAssertEqual(count, 32)
        if let path = ProcessInfo.processInfo.environment["TOOLKIT_TEST_TS"] {
            try stream.write(to: URL(fileURLWithPath: path))
        }
    }
}

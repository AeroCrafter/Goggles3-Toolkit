import Foundation
import Darwin

private final class LocalRequests: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }

    static func load(_ request: URLRequest) async throws -> Data {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.timeoutIntervalForResource = request.timeoutInterval
        let session = URLSession(configuration: config, delegate: LocalRequests(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        let (bytes, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            throw LinkError("设备拒绝播放，请让眼镜停留在无线投屏页面。")
        }
        var data = Data()
        for try await byte in bytes {
            guard data.count < 256 * 1024 else { throw LinkError("设备描述过长。") }
            data.append(byte)
        }
        return data
    }
}

public struct Renderer: Identifiable, Hashable, Sendable {
    public let name: String
    let control: URL
    let service: String
    public var id: URL { control }
    public var host: String { control.host ?? "" }
    static let features = "DLNA.ORG_OP=00;DLNA.ORG_CI=1;DLNA.ORG_FLAGS=01100000000000000000000000000000"
    private static let prefix = "urn:schemas-upnp-org:service:AVTransport:"

    static func valid(_ url: URL, host: String) -> Bool {
        url.scheme == "http" && url.host == host && url.user == nil && url.password == nil
            && (1...65535).contains(url.port ?? 80)
    }

    static func location(_ response: String, from host: String) -> URL? {
        let parts = host.split(separator: ".").compactMap { UInt8($0) }
        guard parts.count == 4, parts[0] == 10 || parts.prefix(2) == [192, 168] ||
            parts.prefix(2) == [169, 254] || (parts[0] == 172 && (16...31).contains(parts[1])) else { return nil }
        let lines = response.split(whereSeparator: \.isNewline)
        guard lines.first?.hasPrefix("HTTP/1.1 200") == true else { return nil }
        for line in lines {
            let fields = line.split(separator: ":", maxSplits: 1)
            if fields.count == 2, fields[0].lowercased() == "location",
               let url = URL(string: fields[1].trimmingCharacters(in: .whitespaces)), valid(url, host: host) {
                return url
            }
        }
        return nil
    }

    static func parse(_ data: Data, at url: URL) -> Renderer? {
        guard let host = url.host, let xml = String(data: data, encoding: .utf8),
              !xml.localizedCaseInsensitiveContains("<!DOCTYPE"),
              let doc = try? XMLDocument(xmlString: xml, options: .nodeLoadExternalEntitiesNever) else { return nil }
        func value(_ node: XMLNode, _ name: String) -> String? {
            node.children?.first { $0.localName == name }?.stringValue?.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        let base = doc.rootElement().flatMap { value($0, "URLBase") }.flatMap(URL.init(string:)) ?? url
        guard valid(base, host: host) else { return nil }
        for item in (try? doc.nodes(forXPath: "//*[local-name()='service']")) ?? [] {
            guard let type = value(item, "serviceType"), type.hasPrefix(prefix),
                  UInt8(type.dropFirst(prefix.count)) != nil, let path = value(item, "controlURL"),
                  let endpoint = URL(string: path, relativeTo: base)?.absoluteURL,
                  valid(endpoint, host: host) else { continue }
            let name = item.parent?.parent.flatMap { value($0, "friendlyName") } ?? "DLNA"
            return Renderer(name: String(name.prefix(64)), control: endpoint, service: type)
        }
        return nil
    }

    private static func search() throws -> Set<URL> {
        let socket = try LinkSocket(fd: Darwin.socket(AF_INET, SOCK_DGRAM, 0))
        var group = ipv4("239.255.255.250", 1900)
        for kind in [prefix + "1", "urn:schemas-upnp-org:device:MediaRenderer:1", "ssdp:all"] {
            let query = "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\nST: \(kind)\r\n\r\n"
            let n = address(&group) { sendto(socket.fd, query, query.utf8.count, 0, $0, $1) }
            guard n > 0 else { throw LinkError("无法搜索眼镜。请检查 Wi-Fi 和系统的本地网络权限。") }
        }
        var urls = Set<URL>()
        var pollFD = pollfd(fd: socket.fd, events: Int16(POLLIN), revents: 0)
        let until = ContinuousClock.now + .seconds(2)
        while ContinuousClock.now < until && !Task.isCancelled && urls.count < 24 {
            guard poll(&pollFD, 1, 100) > 0 else { continue }
            var peer = sockaddr_in(), buffer = [UInt8](repeating: 0, count: 8192)
            var size = socklen_t(MemoryLayout<sockaddr_in>.size)
            let count = address(&peer) { p, _ in recvfrom(socket.fd, &buffer, 8192, 0, p, &size) }
            guard count > 0, let url = location(String(decoding: buffer.prefix(count), as: UTF8.self),
                                               from: ipString(peer)) else { continue }
            urls.insert(url)
        }
        return urls
    }

    public static func discover() async throws -> [Renderer] {
        // Only descriptors from the responding interface address, never arbitrary LOCATION URLs.
        let urls = try await Task.detached(priority: .userInitiated) { try search() }.value
        try Task.checkCancellation()
        return await withTaskGroup(of: Renderer?.self) { group in
            for url in urls {
                group.addTask {
                    guard let data = try? await LocalRequests.load(URLRequest(url: url, timeoutInterval: 3)) else { return nil }
                    return parse(data, at: url)
                }
            }
            var results: [URL: Renderer] = [:]
            for await device in group {
                if let device { results[device.control] = device }
            }
            return results.values.sorted { $0.host < $1.host }
        }
    }

    func invoke(_ action: String, url: URL? = nil) async throws {
        var arguments = "<InstanceID>0</InstanceID>"
        if let media = url?.absoluteString {
            let metadata = """
            <DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">
            <item id="1" parentID="0" restricted="1"><dc:title>Goggles Toolkit</dc:title>
            <upnp:class>object.item.videoItem</upnp:class>
            <res protocolInfo="http-get:*:video/mp2t:\(Self.features)">\(media)</res></item></DIDL-Lite>
            """.replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
            arguments += "<CurrentURI>\(media)</CurrentURI><CurrentURIMetaData>\(metadata)</CurrentURIMetaData>"
        } else if action == "Play" { arguments += "<Speed>1</Speed>" }
        let body = """
        <?xml version="1.0" encoding="utf-8"?>
        <s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
        <s:Body><u:\(action) xmlns:u="\(service)">\(arguments)</u:\(action)></s:Body></s:Envelope>
        """
        var request = URLRequest(url: control, timeoutInterval: action == "Play" ? 20 : 5)
        request.httpMethod = "POST"
        request.httpBody = Data(body.utf8)
        request.setValue("text/xml; charset=\"utf-8\"", forHTTPHeaderField: "Content-Type")
        request.setValue("\"\(service)#\(action)\"", forHTTPHeaderField: "SOAPAction")
        _ = try await LocalRequests.load(request)
    }
}

func ipString(_ addr: sockaddr_in) -> String {
    var ip = addr.sin_addr
    var chars = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
    inet_ntop(AF_INET, &ip, &chars, socklen_t(chars.count))
    return String(cString: chars)
}

/// One selected peer and an unguessable, per-session path. Never bind 0.0.0.0.
final class LiveOrigin: Sendable {
    private let listener = try? LinkSocket()
    private let peer: String
    let url: URL

    init(peer: String) throws {
        self.peer = peer
        let error = LinkError("无法在本地网络提供画面。")
        let route = try LinkSocket(fd: socket(AF_INET, SOCK_DGRAM, 0))
        var target = ipv4(peer, 1900), local = sockaddr_in()
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        guard let server = listener,
              address(&target, { connect(route.fd, $0, $1) }) == 0,
              address(&local, { p, _ in getsockname(route.fd, p, &size) }) == 0,
              local.sin_addr.s_addr != 0 else { throw error }
        local.sin_port = 0
        guard address(&local, { bind(server.fd, $0, $1) }) == 0, listen(server.fd, 4) == 0,
              address(&local, { p, _ in getsockname(server.fd, p, &size) }) == 0,
              let media = URL(string: "http://\(ipString(local)):\(UInt16(bigEndian: local.sin_port))/\(UUID().uuidString)/screen.ts")
        else { throw error }
        url = media
    }

    func acceptViewer(stopped: () -> Bool) throws -> LinkSocket {
        guard let listener else { throw LinkError("无法创建共享连接。") }
        var event = pollfd(fd: listener.fd, events: Int16(POLLIN), revents: 0)
        let deadline = ContinuousClock.now + .seconds(22)
        while !stopped() && ContinuousClock.now < deadline {
            guard poll(&event, 1, 150) > 0 else { continue }
            var source = sockaddr_in(), n = socklen_t(MemoryLayout<sockaddr_in>.size)
            let client = try LinkSocket(fd: address(&source) { ptr, _ in accept(listener.fd, ptr, &n) })
            guard ipString(source) == peer else { continue }
            var bytes = Data()
            repeat {
                var chunk = [UInt8](repeating: 0, count: 1024)
                let read = recv(client.fd, &chunk, 1024, 0)
                if read <= 0 { break }
                bytes.append(contentsOf: chunk.prefix(read))
            } while bytes.count < 8192 && bytes.range(of: Data("\r\n\r\n".utf8)) == nil && !stopped() && .now < deadline
            let request = String(decoding: bytes, as: UTF8.self)
            let head = request.hasPrefix("HEAD \(url.path) HTTP/")
            guard request.contains("\r\n\r\n"), head || request.hasPrefix("GET \(url.path) HTTP/") else { continue }
            let header = "HTTP/1.0 200 OK\r\nContent-Type: video/mp2t\r\nCache-Control: no-store\r\nAccept-Ranges: none\r\ntransferMode.dlna.org: Streaming\r\ncontentFeatures.dlna.org: \(Renderer.features)\r\nConnection: close\r\n\r\n"
            try client.sendAll(Data(header.utf8))
            if !head { return client }
        }
        throw LinkError("眼镜未请求画面。请确认无线投屏页面已打开，并允许本地网络访问。")
    }
}

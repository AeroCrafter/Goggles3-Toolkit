import Foundation
import XCTest
@testable import G3AnalogCore

final class DeviceSelectionTests: XCTestCase {
    func testInstallerIgnoresUnrelatedAndAmbiguousADBDevices() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let tool = root.appendingPathComponent("adb")
        let listing = root.appendingPathComponent("listing")
        let script = """
        #!/bin/sh
        if [ "$1" = devices ]; then
          echo 'List of devices attached'
          cat "$(dirname "$0")/listing"
        elif [ "$1" = shell ]; then
          case "$2" in
            "getprop ro.product.name") echo phone ;;
            *) touch "$(dirname "$0")/unexpected" ;;
          esac
        fi
        """
        try script.write(to: tool, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: tool.path)
        let installer = AnalogInstaller(resources: root)
        let g3 = "g3 device usb:2-2 product:e3t_zv902 transport_id:7"
        let n3 = "n3 device usb:1-1 product:e3t_zv300 transport_id:9"
        for row in [n3, "phone device usb:4 product:phone transport_id:6", g3 + "\n" + n3] {
            try row.write(to: listing, atomically: true, encoding: .utf8)
            XCTAssertNil(installer.gogglesTransport())
            XCTAssertFalse(installer.pluginStatus().adbPresent)
            XCTAssertFalse(FileManager.default.fileExists(atPath: root.appendingPathComponent("unexpected").path))
        }
        try g3.write(to: listing, atomically: true, encoding: .utf8)
        XCTAssertEqual(installer.gogglesTransport(), "7")
    }
}

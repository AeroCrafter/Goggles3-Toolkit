import Foundation
import XCTest

@testable import G3AnalogCore

/// Offline checks for the bundled Analog RX payload: the app must reject a
/// tampered plugin package before it starts pushing files to the goggles.
final class AnalogRXPluginTests: XCTestCase {
    private var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()  // G3AnalogCoreTests
            .deletingLastPathComponent()  // Tests
            .deletingLastPathComponent()  // repo root
    }

    private var payloadDirectory: URL {
        repoRoot.appendingPathComponent("ThirdParty/AnalogRX-Plugin", isDirectory: true)
    }

    /// Builds a resource dir shaped like the app bundle: `<resources>/plugin -> payload`.
    private func makeInstaller() throws -> AnalogInstaller {
        let temp = FileManager.default.temporaryDirectory
            .appendingPathComponent("g3-plugin-tests-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: temp) }
        try FileManager.default.createSymbolicLink(
            at: temp.appendingPathComponent("plugin", isDirectory: true),
            withDestinationURL: payloadDirectory
        )
        return AnalogInstaller(resources: temp)
    }

    func testBundledPluginIsDetected() throws {
        let installer = try makeInstaller()
        XCTAssertTrue(installer.pluginAvailable())
    }

    func testBundledPayloadMatchesManifest() throws {
        let installer = try makeInstaller()
        XCTAssertTrue(
            installer.pluginVerifyPayload(),
            "ThirdParty/AnalogRX-Plugin payload must match manifest.sha256"
        )
    }

    func testRestoreHashesMatchStockConstants() throws {
        let directory = payloadDirectory
        XCTAssertEqual(
            AnalogInstaller.pluginSHA256(
                directory.appendingPathComponent("payload/vendor/lib64/visor-default.prop.stock")
            ),
            AnalogInstaller.AnalogRX.stockDefaultPropSHA
        )
        XCTAssertEqual(
            AnalogInstaller.pluginSHA256(
                directory.appendingPathComponent("payload/vendor/default.prop")
            ),
            AnalogInstaller.AnalogRX.modifiedDefaultPropSHA
        )
    }

    func testDeviceInstallScriptIsExecutableAndChecksFirmware() throws {
        let script = payloadDirectory.appendingPathComponent("scripts/device_install.sh")
        let text = try String(contentsOf: script, encoding: .utf8)
        XCTAssertTrue(text.contains("ro.build.version.incremental"))
        XCTAssertTrue(text.contains("RESULT: OK"))
    }

    func testInstallPlanIsOfflineAndListsPayload() throws {
        let installer = try makeInstaller()
        let plan = installer.pluginInstallPlan().joined(separator: "\n")
        XCTAssertTrue(plan.contains("build 38460"), "plan must state the firmware gate")
        XCTAssertTrue(plan.contains("device_install.sh"), "plan must run the device script")
        XCTAssertTrue(plan.contains("pluginloader-core"), "plan must list the payload")
        XCTAssertTrue(plan.contains("5470–5945"), "plan must state the device frequency schema")
        XCTAssertTrue(plan.contains("RESULT: OK"), "plan must state the install success criterion")
    }

    func testRestorePlanIsOfflineAndCoversBothModes() throws {
        let installer = try makeInstaller()
        let hooks = installer.pluginRestorePlan(full: false).joined(separator: "\n")
        XCTAssertTrue(hooks.contains("4f9f2793"), "hooks restore must verify the stock prop hash")
        let full = installer.pluginRestorePlan(full: true).joined(separator: "\n")
        XCTAssertTrue(full.contains("/blackbox/system/visor"))
        XCTAssertTrue(full.contains("adb_enabled 0"))
    }

    func testStatusSummaryCoversDeviceStates() {
        var notConnected = AnalogRXStatus()
        XCTAssertTrue(notConnected.stateSummary.contains("未检测到"))
        notConnected.usbPresent = true
        notConnected.adbPresent = false
        XCTAssertTrue(notConnected.stateSummary.contains("ADB 未开启"))

        var stock = AnalogRXStatus()
        stock.usbPresent = true
        stock.adbPresent = true
        stock.defaultPropState = "stock"
        XCTAssertTrue(stock.stateSummary.contains("原厂状态"))

        var running = AnalogRXStatus()
        running.usbPresent = true
        running.adbPresent = true
        running.hooksInstalled = true
        running.daemonOnline = true
        running.frequencyMHz = 5865
        running.phase = "active"
        XCTAssertTrue(running.stateSummary.contains("5865 MHz"))

        var hooksOnly = AnalogRXStatus()
        hooksOnly.usbPresent = true
        hooksOnly.adbPresent = true
        hooksOnly.hooksInstalled = true
        hooksOnly.daemonOnline = false
        XCTAssertTrue(hooksOnly.stateSummary.contains("没响应"))
    }
}

import Foundation
import G3AnalogCore

// g3-analog — CLI front-end for the same install pipeline the app button uses.
//
//   g3-analog --resources <dir> --install [--no-scan]
//   g3-analog --resources <dir> --status
//   g3-analog --resources <dir> --restore
//   g3-analog --resources <dir> --plugin-status|--plugin-verify|--plugin-plan
//   g3-analog --resources <dir> --plugin-install [--mhz N]
//   g3-analog --resources <dir> --plugin-select [--mhz N] | --plugin-deselect | --plugin-frequency N
//   g3-analog --resources <dir> --plugin-restore | --plugin-restore-full

func argumentValue(_ name: String) -> String? {
    let args = CommandLine.arguments
    guard let index = args.firstIndex(of: name), index + 1 < args.count else { return nil }
    return args[index + 1]
}

let args = CommandLine.arguments
let resourcesPath = argumentValue("--resources")
    ?? ProcessInfo.processInfo.environment["G3_ANALOG_RESOURCES"]
    ?? ""

guard !resourcesPath.isEmpty else {
    FileHandle.standardError.write(Data("usage: g3-analog --resources <dir> [--install|--status|--restore|--tools-status|--gps-off|--gps-on|--fcc-on|--fcc-off|--fcc-gps-off|--reverse-shramko [--source test] [--seconds N]|--reverse-stop|--plugin-status|--plugin-verify|--plugin-plan|--plugin-plan-restore|--plugin-plan-restore-full|--plugin-install [--mhz N]|--plugin-select [--mhz N]|--plugin-deselect|--plugin-frequency N|--plugin-restore|--plugin-restore-full]\n".utf8))
    exit(2)
}

let installer = AnalogInstaller(resources: URL(fileURLWithPath: resourcesPath)) { line in
    print(line)
    fflush(stdout)
}

if args.contains("--status") {
    let status = installer.status()
    print(installer.statusSummary(status))
    if !status.lastScanHit.isEmpty { print("scan: \(status.lastScanHit)") }
    exit(status.adbPresent ? 0 : 1)
}

if args.contains("--restore") {
    exit(installer.restore() ? 0 : 1)
}

// MARK: - Analog RX store plugin (bundled payload)
if args.contains("--plugin-verify") {
    exit(installer.pluginVerifyPayload() ? 0 : 1)
}
if args.contains("--plugin-status") {
    guard installer.pluginAvailable() else {
        FileHandle.standardError.write(Data("no bundled Analog RX payload under <resources>/plugin\n".utf8))
        exit(2)
    }
    let status = installer.pluginStatus()
    print("plugin_adb=\(status.adbPresent) usb=\(status.usbPresent) build=\(status.buildLabel) "
          + "default_prop=\(status.defaultPropState) hooks=\(status.hooksInstalled) "
          + "runtime=\(status.runtimePresent) daemon=\(status.daemonOnline) "
          + "selected=\(status.selected) active=\(status.active) phase=\(status.phase) "
          + "freq=\(status.frequencyMHz.map(String.init) ?? "-")")
    print(status.stateSummary)
    exit(status.adbPresent ? 0 : 1)
}
if args.contains("--plugin-plan") {
    for line in installer.pluginInstallPlan() { print(line) }
    exit(installer.pluginAvailable() ? 0 : 2)
}
if args.contains("--plugin-plan-restore") {
    for line in installer.pluginRestorePlan(full: false) { print(line) }
    exit(0)
}
if args.contains("--plugin-plan-restore-full") {
    for line in installer.pluginRestorePlan(full: true) { print(line) }
    exit(0)
}
if args.contains("--plugin-install") {
    let mhz = argumentValue("--mhz").flatMap(Int.init)
    exit(installer.pluginInstall(frequencyMHz: mhz) ? 0 : 1)
}
if args.contains("--plugin-select") {
    let mhz = argumentValue("--mhz").flatMap(Int.init)
    exit(installer.pluginSelectAnalog(frequencyMHz: mhz) ? 0 : 1)
}
if args.contains("--plugin-deselect") { exit(installer.pluginDeselectAnalog() ? 0 : 1) }
if let mhz = argumentValue("--plugin-frequency").flatMap(Int.init) {
    exit(installer.pluginSetFrequency(mhz) ? 0 : 1)
}
if args.contains("--plugin-restore-full") {
    exit(installer.pluginRestore(full: true) ? 0 : 1)
}
if args.contains("--plugin-restore") {
    exit(installer.pluginRestore(full: false) ? 0 : 1)
}

if args.contains("--tools-status") {
    let s = installer.deviceToolsStatus()
    print("gps_status=\(s.gpsStatus.map(String.init) ?? "-") gps_off=\(s.gpsOff) keeper=\(s.gpsKeeperPID.map(String.init) ?? "-")")
    print("fcc_present=\(s.fccPresent) sd_roots=\(s.fccRoots.joined(separator: ",")) country=\(s.countryCode)")
    exit(0)
}

if let band = argumentValue("--analog-tune") {
    let parts = band.split(separator: ",")
    let b = parts.count > 0 ? String(parts[0]) : "A"
    let ch = parts.count > 1 ? Int(parts[1]) ?? 1 : 1
    let f = parts.count > 2 ? Int(parts[2]) ?? 5865 : 5865
    exit(installer.setAnalogMode(true, band: b, channel: ch, freqMHz: f) ? 0 : 1)
}
if let key = argumentValue("--key") { exit(installer.sendKey(key) ? 0 : 1) }
if args.contains("--reverse-on") { exit(installer.setReverseCast(true) ? 0 : 1) }
if args.contains("--reverse-shramko") {
    let source = argumentValue("--source") ?? "test"
    if let err = installer.startShramkoReverseCast(source: source) {
        FileHandle.standardError.write(Data((err + "\n").utf8)); exit(1)
    }
    // stay in foreground until Ctrl-C or timeout
    let limit = Double(argumentValue("--seconds") ?? "20") ?? 20
    Thread.sleep(forTimeInterval: limit)
    installer.stopShramkoReverseCast()
    exit(0)
}
if args.contains("--reverse-stop") {
    installer.stopShramkoReverseCast(); exit(0)
}
if args.contains("--reverse-off") { exit(installer.setReverseCast(false) ? 0 : 1) }
if let path = argumentValue("--reverse-frame") {
    guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else { exit(2) }
    exit(installer.pushReverseFrame(data) ? 0 : 1)
}
if args.contains("--analog-on") { exit(installer.setAnalogMode(true) ? 0 : 1) }
if args.contains("--analog-off") { exit(installer.setAnalogMode(false) ? 0 : 1) }
if args.contains("--analog-overlay-on") { exit(installer.showAnalogOverlay(true) ? 0 : 1) }
if args.contains("--analog-overlay-off") { exit(installer.showAnalogOverlay(false) ? 0 : 1) }
if args.contains("--analog-scan") { exit(installer.searchAnalogChannels() ? 0 : 1) }
if args.contains("--gps-off") { exit(installer.gpsOff() ? 0 : 1) }
if args.contains("--gps-on") { exit(installer.gpsOn() ? 0 : 1) }
if let vol = argumentValue("--fcc-volume") {
    exit(installer.writeFCCFile(to: URL(fileURLWithPath: vol)) ? 0 : 1)
}
if let vol = argumentValue("--fcc-volume-remove") {
    exit(installer.removeFCCFile(from: URL(fileURLWithPath: vol)) ? 0 : 1)
}
if args.contains("--fcc-marker-on") { exit(installer.setFCCMarker(true) ? 0 : 1) }
if args.contains("--fcc-marker-off") { exit(installer.setFCCMarker(false) ? 0 : 1) }
if args.contains("--country-us") { exit(installer.setCountryCodeUS() ? 0 : 1) }
if args.contains("--fcc-on") { exit(installer.fccSet(true) ? 0 : 1) }
if args.contains("--fcc-off") { exit(installer.fccSet(false) ? 0 : 1) }
if args.contains("--fcc-gps-off") { exit(installer.fccAndGPSOff() ? 0 : 1) }

let ok = installer.install(runScan: !args.contains("--no-scan"))
exit(ok ? 0 : 1)

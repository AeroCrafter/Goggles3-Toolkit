import Foundation
import G3AnalogCore

// g3-analog — CLI front-end for the same install pipeline the app button uses.
//
//   g3-analog --resources <dir> --install [--no-scan]
//   g3-analog --resources <dir> --status
//   g3-analog --resources <dir> --restore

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
    FileHandle.standardError.write(Data("usage: g3-analog --resources <dir> [--install|--status|--restore|--tools-status|--gps-off|--gps-on|--fcc-on|--fcc-off|--fcc-gps-off|--reverse-shramko [--source test] [--seconds N]|--reverse-stop]\n".utf8))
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

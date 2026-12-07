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
    FileHandle.standardError.write(Data("usage: g3-analog --resources <dir> [--install|--status|--restore]\n".utf8))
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

let ok = installer.install(runScan: !args.contains("--no-scan"))
exit(ok ? 0 : 1)

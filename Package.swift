// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Goggles3Toolkit",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "goggles-mirror", targets: ["MirrorReceiver"]),
        .executable(name: "Goggles3Toolkit", targets: ["Goggles3Toolkit"]),
        .executable(name: "g3-usb-receiver", targets: ["G3USBReceiver"]),
        .executable(name: "g3-usb-probe", targets: ["G3USBProbe"]),
        .executable(name: "g3-iq-decode", targets: ["G3IQDecode"]),
        .executable(name: "g3-analog", targets: ["G3Analog"]),
        .executable(name: "AnalogRXInstaller", targets: ["AnalogRXInstaller"]),
        .executable(name: "g3-duml-adb", targets: ["G3DumlAdb"]),
    ],
    targets: [
        .target(name: "GogglesVideo"),
        .target(name: "GogglesLink", swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(name: "MirrorReceiver", dependencies: ["GogglesLink"]),
        .testTarget(name: "GogglesLinkTests", dependencies: ["GogglesLink"]),
        .target(name: "AnalogVideo"),
        .target(name: "G3AnalogCore", dependencies: ["GogglesLink"], path: "Sources/G3AnalogCore",
                swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(name: "G3IQDecode", dependencies: ["AnalogVideo"]),
        .executableTarget(name: "Goggles3Toolkit", dependencies: ["GogglesVideo", "G3AnalogCore", "GogglesLink"],
                          swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(
            name: "G3USBReceiver",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .executableTarget(
            name: "G3USBProbe",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .executableTarget(name: "G3Analog", dependencies: ["G3AnalogCore"], path: "Sources/G3Analog"),
        .executableTarget(name: "AnalogRXInstaller", dependencies: ["G3AnalogCore"],
                          path: "Sources/AnalogRXInstaller",
                          swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(
            name: "G3DumlAdb",
            path: "Sources/G3DumlAdb",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .testTarget(name: "G3AnalogCoreTests", dependencies: ["G3AnalogCore"]),
        .testTarget(name: "GogglesVideoTests", dependencies: ["GogglesVideo"]),
        .testTarget(name: "AnalogVideoTests", dependencies: ["AnalogVideo"]),
    ]
)

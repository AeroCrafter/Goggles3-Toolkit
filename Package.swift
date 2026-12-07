// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Goggles3Toolkit",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Goggles3Toolkit", targets: ["Goggles3Toolkit"]),
        .executable(name: "g3-usb-receiver", targets: ["G3USBReceiver"]),
        .executable(name: "g3-usb-probe", targets: ["G3USBProbe"]),
        .executable(name: "g3-iq-decode", targets: ["G3IQDecode"]),
    ],
    targets: [
        .target(name: "GogglesVideo"),
        .target(name: "AnalogVideo"),
        .executableTarget(name: "G3IQDecode", dependencies: ["AnalogVideo"]),
        .executableTarget(name: "Goggles3Toolkit", dependencies: ["GogglesVideo"]),
        .executableTarget(
            name: "G3USBReceiver",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .executableTarget(
            name: "G3USBProbe",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .testTarget(name: "GogglesVideoTests", dependencies: ["GogglesVideo"]),
        .testTarget(name: "AnalogVideoTests", dependencies: ["AnalogVideo"]),
    ]
)

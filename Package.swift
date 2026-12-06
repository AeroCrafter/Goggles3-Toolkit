// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Goggles3Toolkit",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Goggles3Toolkit", targets: ["Goggles3Toolkit"]),
        .executable(name: "g3-usb-receiver", targets: ["G3USBReceiver"]),
    ],
    targets: [
        .target(name: "GogglesVideo"),
        .executableTarget(name: "Goggles3Toolkit", dependencies: ["GogglesVideo"]),
        .executableTarget(
            name: "G3USBReceiver",
            linkerSettings: [.linkedFramework("IOKit"), .linkedFramework("CoreFoundation")]
        ),
        .testTarget(name: "GogglesVideoTests", dependencies: ["GogglesVideo"]),
    ]
)

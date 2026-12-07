import Foundation

/// Direct evdev key injection for the goggles.
///
/// The injected *stock* UI (`dji_glasses` with LD_PRELOAD mods) reads keys via
/// `MxUserInput` from `/dev/input`, so Android `input keyevent`/`input tap` does
/// not reach it.  The working path (verified on G3 fw 1600) is Linux evdev
/// codes through `sendevent`; it needs root + SELinux permissive, both of which
/// the install pipeline prepares.
///
/// Devices from `getevent -pl` on G3:
///   event0 "gpio_keys": KEY_ENTER (28), KEY_BACK (158)
///   event1: 5D stick / remaining navigation
///
/// Keep this free of UI dependencies so both the remote-input bridge and the
/// CLI can reuse it.
public enum EvdevSend {
    public enum Key: Int {
        case back = 158
        case enter = 28
        case up = 103
        case down = 108
        case left = 105
        case right = 106
    }

    /// `adb shell` argument that presses and releases `key` on `device`.
    public static func command(_ key: Key, device: String = "/dev/input/event0") -> String {
        "sendevent \(device) 1 \(key.rawValue) 1; sendevent \(device) 0 0 0; "
        + "sendevent \(device) 1 \(key.rawValue) 0; sendevent \(device) 0 0 0"
    }

    /// Convenience for callers that already have an `adb` runner.
    public static func arguments(_ key: Key, device: String = "/dev/input/event0") -> [String] {
        ["shell", command(key, device: device)]
    }
}

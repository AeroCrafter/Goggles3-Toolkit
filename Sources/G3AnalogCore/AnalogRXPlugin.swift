import CryptoKit
import Foundation

/// Device-side state of the **Analog RX** store plugin, read over ADB.
///
/// The plugin is a persistent runtime (`/blackbox/system/visor`) plus five
/// `/vendor` boot hooks; it is installed by `ThirdParty/AnalogRX-Plugin`'s payload
/// and replaced the stock `dji_glasses` UI with the visor GUI.  This type only
/// describes what the goggles report.
public struct AnalogRXStatus: Sendable {
    public var usbPresent = false
    public var adbPresent = false
    public var build = ""
    /// `adb shell id` reports uid=0 (needed before any /vendor write).
    public var root = false
    public var battery: Int?
    /// `pluginloaderctl` exists (the runtime tree has been installed).
    public var runtimePresent = false
    /// At least one `libvisor-boot-prep-*.so` hook is present in `/vendor/lib64`.
    public var hooksInstalled = false
    /// `stock` / `modified` / `unknown` / `missing`
    public var defaultPropState = "unknown"
    /// `pluginloaderctl invoke analog-video.status` answered with JSON.
    public var daemonOnline = false
    public var installed = false
    public var selected = false
    public var active = false
    public var workerRunning = false
    public var phase = ""
    public var frequencyMHz: Int?
    public var updatedAt = Date.distantPast

    public init() {}

    public var buildLabel: String {
        switch build {
        case "": return "未知"
        case "38460": return "01.00.1600 · build 38460"
        default: return "build \(build)"
        }
    }

    public var stateSummary: String {
        if !usbPresent && !adbPresent { return "未检测到眼镜 USB。" }
        if !adbPresent {
            return hooksInstalled
                ? "已检测到眼镜，但 ADB 未开启；/vendor 钩子还在（插件开机仍生效）。"
                : "已检测到眼镜，但 ADB 未开启（打开 ADB 后可查看插件状态）。"
        }
        if defaultPropState == "stock" && !hooksInstalled && !runtimePresent {
            return "原厂状态：没有安装 Analog RX 插件。"
        }
        if hooksInstalled && daemonOnline {
            var text = "插件已安装，pluginloaderd 在线"
            if let frequency = frequencyMHz { text += " · \(frequency) MHz" }
            if selected || active { text += " · 模拟画面已启用" }
            if !phase.isEmpty { text += " · phase=\(phase)" }
            return text + "。"
        }
        if hooksInstalled && !daemonOnline {
            return "钩子在，但 pluginloaderd 没响应：重启眼镜，或重装插件。"
        }
        if !hooksInstalled && runtimePresent {
            return "/vendor 钩子已卸（运行时树还在）：重启后插件不生效；可重装或彻底恢复。"
        }
        return "状态未知（default.prop=\(defaultPropState)，钩子=\(hooksInstalled)，运行时=\(runtimePresent)）。"
    }
}

// MARK: - Analog RX store plugin (bundled payload)

public extension AnalogInstaller {
    /// Constants for the Analog RX plugin bundled under `Resources/analog/plugin`.
    enum AnalogRX {
        public static let pluginName = "Analog RX"
        /// Staging directory on the goggles (`device_install.sh` expects exactly this path).
        public static let remoteRoot = "/data/local/tmp/g3ai"
        /// Persistent runtime tree created by the opkg packages.
        public static let runtimeRoot = "/blackbox/system/visor"
        /// Runtime control binary (`pluginloaderctl invoke ...`).
        public static let control = "/blackbox/system/visor/bin/pluginloaderctl"
        /// Stash for files moved away by the restore path.
        public static let stashRoot = "/data/local/tmp/g3reset"
        /// Only `01.00.1600` (build 38460) is covered by the payload's opkg layout.
        public static let requiredBuild = "38460"
        /// `analog-video.configuration.set` schema: Band 4 range only (MHz).
        public static let minFrequency = 5470
        public static let maxFrequency = 5945
        /// SELinux enforcing word (`/dev/mem` 0x17B6648) for build 38460.
        public static let selinuxWordAddress = "0x17B6648"
        public static let selinuxWordEnforcing: UInt32 = 0x0100_0100
        public static let selinuxWordPermissive: UInt32 = 0x0100_0000
        /// 210-byte stock `/vendor/default.prop` (sha256).
        public static let stockDefaultPropSHA = "4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015"
        /// Stock prop with the `ro.boot.json=/vendor/lib64/visor-gui.json` injection.
        public static let modifiedDefaultPropSHA = "acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41"
        /// The four files the installer adds to `/vendor/lib64`.
        public static let hookFiles = [
            "libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so",
            "libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so",
            "visor-gui.json",
            "visor-default.prop.stock",
        ]
        /// Extra visor traces removed by the "full" restore (same list as G3Reset).
        public static let miscGlobs = [
            "/blackbox/system/visor.bak.*",
            "/blackbox/system/visor.offline-broken",
            "/blackbox/system/visor-update",
            "/blackbox/upgrade/visor-bootstrap-*",
            "/data/local/tmp/visor-offline*",
            "/data/local/tmp/package_visor.sh",
            "/data/export/exported/visor_evidence.json",
        ]
    }

    /// The bundled plugin directory, or nil when the app was built without it.
    func pluginBundleURL() -> URL? {
        let dir = resources.appendingPathComponent("plugin", isDirectory: true)
        let fm = FileManager.default
        guard fm.fileExists(atPath: dir.appendingPathComponent("payload").path),
              fm.fileExists(atPath: dir.appendingPathComponent("scripts/device_install.sh").path),
              fm.fileExists(atPath: dir.appendingPathComponent("manifest.sha256").path) else {
            return nil
        }
        return dir
    }

    /// True when the app bundle contains the store plugin payload.
    public func pluginAvailable() -> Bool { pluginBundleURL() != nil }

    // MARK: - Status

    /// Read the plugin/runtime state from the goggles.  Never mutates anything.
    public func pluginStatus() -> AnalogRXStatus {
        var status = AnalogRXStatus()
        status.updatedAt = Date()
        status.usbPresent = gogglesUSBPresent()
        adb(["start-server"])
        guard pluginHasADBDevice() else { return status }
        status.adbPresent = true
        status.build = pluginShellTrim("getprop ro.build.version.incremental")
        status.root = adbShell("id").output.contains("uid=0")
        status.battery = pluginBattery()
        let propHash = pluginShellTrim("sha256sum /vendor/default.prop 2>/dev/null | cut -d' ' -f1")
        switch propHash {
        case AnalogRX.stockDefaultPropSHA: status.defaultPropState = "stock"
        case AnalogRX.modifiedDefaultPropSHA: status.defaultPropState = "modified"
        case "": status.defaultPropState = "missing"
        default: status.defaultPropState = "unknown"
        }
        let hookCount = Int(pluginShellTrim("ls /vendor/lib64/libvisor-boot-prep-* 2>/dev/null | wc -l")) ?? 0
        status.hooksInstalled = hookCount > 0
        status.runtimePresent = pluginShellTrim("[ -x \(AnalogRX.control) ] && echo yes || echo no") == "yes"
        if status.runtimePresent {
            let out = adbShell("\(AnalogRX.control) invoke analog-video.status 2>&1", timeout: 40).output
            status.daemonOnline = out.contains("{")
            if status.daemonOnline { Self.pluginParseStatus(out, into: &status) }
        }
        status.installed = status.hooksInstalled && status.daemonOnline
        return status
    }

    // MARK: - Dry run (no device required)

    /// Human-readable install plan: firmware gate, every payload file that will
    /// be pushed (size + sha256 check), the remote layout and the device
    /// commands.  Touches nothing; the goggles may be unplugged.
    public func pluginInstallPlan() -> [String] {
        var lines: [String] = ["=== \(AnalogRX.pluginName) 安装计划（dry-run，不碰设备）==="]
        guard let bundle = pluginBundleURL() else {
            lines.append("✗ App 内没有Analog RX 插件载荷（Resources/analog/plugin），无法安装。")
            return lines
        }
        lines.append("载荷目录: \(bundle.path)")
        lines.append("固件要求: build \(AnalogRX.requiredBuild)（fw 01.00.1600）")
        if pluginVerifyPayload(bundle) {
            lines.append("载荷完整性: ✓ manifest.sha256 通过")
        } else {
            lines.append("载荷完整性: ✗ 校验失败（安装会被拒绝）")
        }
        let payload = bundle.appendingPathComponent("payload", isDirectory: true)
        let fm = FileManager.default
        var files: [URL] = [payload.appendingPathComponent("opkg"), payload.appendingPathComponent("opkg.conf")]
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("ipk"), fm: fm))
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("originals"), fm: fm))
        files.append(payload.appendingPathComponent("vendor/default.prop"))
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("vendor/lib64"), fm: fm))
        files.append(bundle.appendingPathComponent("scripts/device_install.sh"))
        var total = 0
        lines.append("推送清单 → \(AnalogRX.remoteRoot)/ :")
        for file in files {
            let size = ((try? fm.attributesOfItem(atPath: file.path))?[.size] as? NSNumber)?.intValue ?? 0
            total += size
            let relative = file.path
                .replacingOccurrences(of: payload.path + "/", with: "")
                .replacingOccurrences(of: bundle.path + "/", with: "")
            lines.append(String(format: "  %8d B  %@", size, relative))
        }
        lines.append("合计 \(files.count) 个文件 / \(total) 字节")
        lines.append("设备端步骤:")
        lines.append("  1. DUML 打开 ADB（必要时），校验 root 与 build == \(AnalogRX.requiredBuild)")
        lines.append("  2. 停掉自研 SDR 守护进程（易失运行时）")
        lines.append("  3. SELinux 切 permissive（selinux_permissive.py，失败退路 devmem 前先校验 0x17B6648）")
        lines.append("  4. 备份 /vendor/default.prop → \(AnalogRX.remoteRoot)/default.prop.stock")
        lines.append("  5. adb push 上述清单（逐文件 wc -c 校验，3 次重试）")
        lines.append("  6. adb shell sh \(AnalogRX.remoteRoot)/device_install.sh（要求输出 RESULT: OK）")
        lines.append("  7. 恢复 SELinux enforcing")
        lines.append("  8. 重启（sysrq，需 permissive）→ 等待 ADB 回来")
        lines.append("  9. 轮询 \(AnalogRX.control) invoke analog-video.status 确认 daemon 在线")
        lines.append(" 10. 可选：configuration.set frequency_mhz（\(AnalogRX.minFrequency)–\(AnalogRX.maxFrequency)），source.set selected=true")
        lines.append("恢复原厂（hooks）: 恢复 default.prop（sha \(String(AnalogRX.stockDefaultPropSHA.prefix(12)))…）+ 移走 4 个 visor 钩子")
        lines.append("彻底恢复（full）: 额外删除 \(AnalogRX.runtimeRoot) 与 visor 痕迹，并关闭 ADB")
        return lines
    }

    /// Dry-run restore plan (hooks / full).
    public func pluginRestorePlan(full: Bool) -> [String] {
        var lines: [String] = ["=== \(AnalogRX.pluginName) \(full ? "彻底" : "钩子") 恢复计划（dry-run，不碰设备）==="]
        lines.append("固件要求: build \(AnalogRX.requiredBuild)")
        lines.append("原厂 default.prop: sha \(AnalogRX.stockDefaultPropSHA)（App 内置副本）")
        lines.append("设备端步骤:")
        lines.append("  1. DUML 打开 ADB / 校验 root")
        lines.append("  2. SELinux 切 permissive")
        lines.append("  3. 原厂 default.prop 来源：设备备份（哈希匹配时）或 App 内置文件")
        lines.append("  4. mount -o remount,rw /vendor；原子替换 /vendor/default.prop；回读 sha 验证")
        lines.append("  5. 把 4 个 visor 钩子 mv 到 \(AnalogRX.stashRoot)/removed-<时间>/")
        lines.append("  6. mount -o remount,ro /vendor")
        if full {
            lines.append("  7. pkill pluginloader*；umount \(AnalogRX.runtimeRoot)/run")
            lines.append("  8. rm -rf \(AnalogRX.runtimeRoot)、visor 痕迹、\(AnalogRX.remoteRoot)、select_analog.sh")
            lines.append("  9. settings put global adb_enabled 0（重启后 ADB 不自启）")
        } else {
            lines.append("  7. 保留 /blackbox/system/visor 运行时（可快速重装）")
        }
        lines.append("  重启眼镜（sysrq，需 permissive）")
        return lines
    }

    /// Emit a progress step to the host app when one is registered.
    private func pluginStep(_ index: Int, of total: Int, _ label: String) {
        onStep?(index, total, label)
    }

    // MARK: - Install

    /// One-click install of the bundled Analog RX plugin.
    ///
    /// Mirrors the official helper's job: preflight firmware, switch SELinux
    /// permissive, push the ~10 MB payload, run `device_install.sh`, reboot
    /// into the visor runtime, verify `analog-video.status`, then select the
    /// analog source.  Blocking; call from a background thread.
    @discardableResult
    public func pluginInstall(frequencyMHz: Int? = nil) -> Bool {
        log("=== 安装 \(AnalogRX.pluginName) 插件 ===")
        guard let bundle = pluginBundleURL() else {
            log("App 内没有Analog RX 插件载荷（Resources/analog/plugin）。请用 scripts/build-app.sh 重新构建 App。")
            return false
        }
        guard pluginVerifyPayload(bundle) else { return false }
        guard pluginAcquireADB() else {
            log("没能打开 ADB。请确认：USB 已连接、DJI Assistant 2 已完全退出。")
            return false
        }
        guard adbShell("id").output.contains("uid=0") else {
            log("ADB shell 不是 root；无法写 /vendor。请先通过 DUML 重新打开 root ADB。")
            return false
        }
        let build = pluginShellTrim("getprop ro.build.version.incremental")
        log("固件 build = \(build.isEmpty ? "未知" : build)")
        guard build == AnalogRX.requiredBuild else {
            log("固件不匹配：Analog RX 插件只覆盖 fw 01.00.1600 / build \(AnalogRX.requiredBuild)"
                + "（当前 \(build.isEmpty ? "未知" : build)）。请先刷到 01.00.1600。")
            return false
        }
        if let battery = pluginBattery(), battery < 20 {
            log("⚠ 电量 \(battery)%：安装最后会重启眼镜，建议先充电再继续。")
        }

        log("[1/8] 停掉自研注入的易失运行时（SDR / ODJI），避免和插件抢射频和 UI…")
        pluginStep(1, of: 8, "准备设备 / 停自研运行时")
        _ = adbShell("pkill -x s2_sdr_daemon 2>/dev/null; "
                     + "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/overlay-on /data/local/tmp/odji/reverse-on; "
                     + "sleep 1; true")

        log("[2/8] 切换 SELinux 为 permissive（临时；重启即恢复）…")
        pluginStep(2, of: 8, "SELinux permissive")
        guard pluginEnsurePermissive() else { return false }

        log("[3/8] 在设备上备份原厂 /vendor/default.prop…")
        pluginStep(3, of: 8, "备份原厂 default.prop")
        _ = adbShell("mkdir -p \(AnalogRX.remoteRoot); "
                     + "[ -f \(AnalogRX.remoteRoot)/default.prop.stock ] || "
                     + "cp -f /vendor/default.prop \(AnalogRX.remoteRoot)/default.prop.stock 2>/dev/null; true")

        log("[4/8] 推送插件载荷（约 10 MB）…")
        pluginStep(4, of: 8, "推送插件载荷")
        guard pluginPushPayload(bundle) else {
            log("载荷推送失败，安装中止（眼镜上的插件文件没有装完）。")
            pluginRestoreEnforcing()
            return false
        }

        log("[5/8] 在眼镜上执行 device_install.sh（opkg 装包 + 写 /vendor 钩子）…")
        pluginStep(5, of: 8, "设备端安装（opkg + /vendor 钩子）")
        let script = "sh \(AnalogRX.remoteRoot)/device_install.sh; echo ---LOG---; tail -60 \(AnalogRX.remoteRoot)/install.log"
        let result = adbShell(script, timeout: 1800) { line in
            let clean = Self.sanitize(line)
            if !clean.isEmpty { self.log("  " + clean) }
        }
        pluginRestoreEnforcing()
        guard result.status == 0, result.output.contains("RESULT: OK") else {
            log("设备端安装脚本没有返回 RESULT: OK（日志见上）。")
            log("可稍后 adb shell tail -100 \(AnalogRX.remoteRoot)/install.log 复查。")
            return false
        }
        log("设备端安装脚本返回 RESULT: OK。")

        log("[6/8] 重启眼镜进入插件运行时…")
        pluginStep(6, of: 8, "重启眼镜")
        // sysrq writes are SELinux-checked; the official helper flips back to
        // permissive right before rebooting for exactly this reason.
        _ = adbShell("setenforce 0 2>/dev/null; echo 0 > /sys/fs/selinux/enforce 2>/dev/null; "
                     + "sync; echo b > /proc/sysrq-trigger", timeout: 20)
        Thread.sleep(forTimeInterval: 5)

        log("[7/8] 等待眼镜重新开机并取得 ADB（最多 4 分钟）…")
        pluginStep(7, of: 8, "等待开机 / 重新取得 ADB")
        guard pluginWaitForADB(timeout: 240) else {
            log("重启后没能重新连上 ADB。眼镜应已进入 visor 界面；插拔数据线后点「刷新状态」再看。")
            return false
        }

        log("[8/8] 安装后验证插件运行时…")
        pluginStep(8, of: 8, "验证运行时")
        var verified = false
        let deadline = Date().addingTimeInterval(120)
        while Date() < deadline {
            let status = pluginStatus()
            if status.daemonOnline {
                verified = true
                log("pluginloaderd 在线：\(status.stateSummary)")
                break
            }
            Thread.sleep(forTimeInterval: 4)
        }
        guard verified else {
            log("插件文件已安装，但 pluginloaderd 还没响应（首次初始化可能较慢）。"
                + "可等待 1 分钟后再点「刷新状态」；仍无响应就重启一次眼镜。")
            return false
        }
        if let frequency = frequencyMHz { _ = pluginSetFrequency(frequency) }
        _ = pluginSelectAnalog()
        log("完成：\(AnalogRX.pluginName) 已安装并切到模拟输入。")
        return true
    }

    // MARK: - Runtime control

    /// Ask the visor runtime to show the analog source (what the helper's
    /// "安装后自动切换" step does).
    @discardableResult
    public func pluginSelectAnalog(frequencyMHz: Int? = nil) -> Bool {
        guard pluginAcquireADB() else { return false }
        let status = pluginStatus()
        guard status.runtimePresent else {
            log("插件运行时不存在（还没安装或已恢复原厂）。")
            return false
        }
        if let frequency = frequencyMHz { _ = pluginSetFrequency(frequency) }
        log("请求切到模拟输入…")
        _ = adbShell("\(AnalogRX.control) invoke analog-video.source.set '{\"selected\":true}' 2>&1", timeout: 60)
        let deadline = Date().addingTimeInterval(30)
        var retried = false
        while Date() < deadline {
            Thread.sleep(forTimeInterval: 3)
            let current = pluginStatus()
            if current.active || current.selected || current.phase == "active" {
                log("已切到模拟：phase=\(current.phase.isEmpty ? "-" : current.phase)")
                return true
            }
            // The goggles ignore the first request while the menu is idle; the
            // official helper re-sends it once near the end of the window.
            if !retried, Date().timeIntervalSince(deadline) > -16 {
                retried = true
                log("再发一次切换请求…")
                _ = adbShell("\(AnalogRX.control) invoke analog-video.source.set '{\"selected\":true}' 2>&1",
                             timeout: 60)
            }
        }
        log("切换请求已发出，但状态还没到 active；可在眼镜上打开一次机型菜单再试。")
        return false
    }

    /// Hand the picture back to the stock UI without touching the plugin files.
    @discardableResult
    public func pluginDeselectAnalog() -> Bool {
        guard pluginAcquireADB() else { return false }
        let out = adbShell("\(AnalogRX.control) invoke analog-video.source.set '{\"selected\":false}' 2>&1",
                           timeout: 60).output
        log("已请求切回原生画面：" + String(out.trimmingCharacters(in: .whitespacesAndNewlines).suffix(160)))
        return true
    }

    /// Tune the plugin's receiver (MHz, 4000–6000).
    @discardableResult
    public func pluginSetFrequency(_ mhz: Int) -> Bool {
        guard (AnalogRX.minFrequency...AnalogRX.maxFrequency).contains(mhz) else {
            log("频点必须在 \(AnalogRX.minFrequency)–\(AnalogRX.maxFrequency) MHz（插件只支持 G3 的 Band 4 范围）。")
            return false
        }
        guard pluginAcquireADB() else { return false }
        let out = adbShell("\(AnalogRX.control) invoke analog-video.configuration.set '{\"frequency_mhz\":\(mhz)}' 2>&1",
                           timeout: 60).output
        log("设置频点 \(mhz) MHz：" + String(out.trimmingCharacters(in: .whitespacesAndNewlines).suffix(160)))
        return true
    }

    // MARK: - Restore

    /// Undo the plugin's boot injection.
    ///
    /// - `full == false`: restore the stock `/vendor/default.prop`, move the four
    ///   visor hooks aside (G3Reset "hooks" mode).  The runtime tree stays for a
    ///   quick re-install.
    /// - `full == true`: additionally delete `/blackbox/system/visor`, the visor
    ///   traces and the installer staging, then disable ADB (G3Reset "full" mode).
    @discardableResult
    public func pluginRestore(full: Bool = false) -> Bool {
        log(full ? "=== 彻底恢复原厂（卸钩子 + 删 visor 运行时）==="
                 : "=== 恢复原厂（只卸 /vendor 钩子）===")
        guard let bundle = pluginBundleURL() else {
            log("App 内没有Analog RX 插件载荷，无法恢复。")
            return false
        }
        guard pluginAcquireADB() else {
            log("需要 ADB 才能恢复：请先打开 ADB（插件装好后 ADB 一般是持久的）。")
            return false
        }
        guard adbShell("id").output.contains("uid=0") else {
            log("ADB shell 不是 root。")
            return false
        }
        let stockLocal = bundle.appendingPathComponent("payload/vendor/lib64/visor-default.prop.stock")
        guard let stockHash = Self.pluginSHA256(stockLocal), stockHash == AnalogRX.stockDefaultPropSHA else {
            log("App 内的原厂 default.prop 校验失败，已中止（不动眼镜）。")
            return false
        }
        guard pluginEnsurePermissive() else { return false }

        let stamp = Self.pluginTimestamp()
        let stash = "\(AnalogRX.stashRoot)/removed-\(stamp)"
        // Prefer the goggles' own backup (made by install), fall back to ours.
        let deviceBackup = "\(AnalogRX.remoteRoot)/default.prop.stock"
        let deviceBackupHash = pluginShellTrim("sha256sum \(deviceBackup) 2>/dev/null | cut -d' ' -f1")
        var stockSrc = deviceBackup
        if deviceBackupHash != AnalogRX.stockDefaultPropSHA {
            log("设备上没有可信的原厂 default.prop 备份，改用 App 内置原厂文件…")
            _ = adbShell("mkdir -p \(AnalogRX.stashRoot)")
            guard pluginPush(stockLocal, to: "\(AnalogRX.stashRoot)/default.prop.stock") else {
                log("推送原厂 default.prop 失败。")
                pluginRestoreEnforcing()
                return false
            }
            stockSrc = "\(AnalogRX.stashRoot)/default.prop.stock"
        }

        _ = adbShell("mount -o remount,rw /vendor 2>&1")
        log("[1/3] 恢复 /vendor/default.prop（原子替换）…")
        pluginStep(1, of: 3, "恢复原厂 default.prop")
        let tmp = "/vendor/default.prop.g3reset.new"
        _ = adbShell("cat \(stockSrc) > \(tmp) && chmod 644 \(tmp) && chown root:root \(tmp) && "
                     + "chcon u:object_r:vendor_file:s0 \(tmp) 2>/dev/null; sync; "
                     + "mv -f \(tmp) /vendor/default.prop 2>&1; true", timeout: 120)
        let restoredHash = pluginShellTrim("sha256sum /vendor/default.prop 2>/dev/null | cut -d' ' -f1")
        guard restoredHash == AnalogRX.stockDefaultPropSHA else {
            log("default.prop 恢复后哈希不对（\(restoredHash.isEmpty ? "读不到" : String(restoredHash.prefix(12)))…）。")
            _ = adbShell("mount -o remount,ro /vendor 2>/dev/null; true")
            pluginRestoreEnforcing()
            return false
        }
        log("  default.prop 已恢复原厂（sha \(String(AnalogRX.stockDefaultPropSHA.prefix(12)))…）")

        log("[2/3] 移走 /vendor/lib64 里的 4 个 visor 钩子…")
        pluginStep(2, of: 3, "移走 visor 钩子")
        _ = adbShell("mkdir -p \(stash)")
        for name in AnalogRX.hookFiles {
            _ = adbShell("mv -f /vendor/lib64/\(name) \(stash)/\(name) 2>/dev/null; true", timeout: 120)
        }
        _ = adbShell("sync; mount -o remount,ro /vendor 2>/dev/null; true")

        if full {
            log("[3/3] 彻底模式：删除 visor 运行时与全部痕迹…")
            pluginStep(3, of: 3, "删除 visor 运行时")
            _ = adbShell("pkill -9 pluginloaderd 2>/dev/null; pkill -9 pluginloader-bulk 2>/dev/null; "
                         + "pkill -9 pluginloader-log-tcp 2>/dev/null; sleep 1; "
                         + "umount \(AnalogRX.runtimeRoot)/run 2>/dev/null; "
                         + "umount -l \(AnalogRX.runtimeRoot)/run 2>/dev/null; true")
            let globs = AnalogRX.miscGlobs.joined(separator: " ")
            _ = adbShell("rm -rf \(AnalogRX.runtimeRoot) \(AnalogRX.runtimeRoot).disabled-* \(globs) "
                         + "\(AnalogRX.remoteRoot) /data/local/tmp/select_analog.sh 2>/dev/null; true", timeout: 300)
            _ = adbShell("settings put global adb_enabled 0 2>&1; sync")
            log("  已删除运行时树、钩子与安装暂存；adb_enabled=0（重启后 ADB 不再自启）。")
        }

        pluginRestoreEnforcing()
        log("重启眼镜回到原厂开机流程…")
        _ = adbShell("setenforce 0 2>/dev/null; sync; echo b > /proc/sysrq-trigger", timeout: 20)
        Thread.sleep(forTimeInterval: 5)
        if full {
            log("彻底恢复后 ADB 会关闭，App 不会再自动连上；请等眼镜开机后用原生界面确认。")
            return true
        }
        _ = pluginWaitForADB(timeout: 180)
        let status = pluginStatus()
        log("恢复后状态：\(status.stateSummary)")
        return status.defaultPropState == "stock"
    }

    // MARK: - Preflight / transport

    /// Verify the bundled payload against `plugin/manifest.sha256`.
    @discardableResult
    public func pluginVerifyPayload() -> Bool {
        guard let bundle = pluginBundleURL() else {
            log("App 内没有Analog RX 插件载荷（Resources/analog/plugin）。")
            return false
        }
        return pluginVerifyPayload(bundle)
    }

    private func pluginVerifyPayload(_ bundle: URL) -> Bool {
        let manifest = bundle.appendingPathComponent("manifest.sha256")
        guard let text = try? String(contentsOf: manifest, encoding: .utf8) else {
            log("缺少 plugin/manifest.sha256（App 资源不完整）。")
            return false
        }
        var checked = 0
        for line in text.split(separator: "\n") {
            let parts = line.split(separator: " ", omittingEmptySubsequences: true)
            guard parts.count == 2 else { continue }
            let want = String(parts[0])
            let relative = String(parts[1]).trimmingCharacters(in: .whitespaces)
            let file = bundle.appendingPathComponent(relative)
            guard let got = Self.pluginSHA256(file) else {
                log("插件载荷缺文件：\(relative)")
                return false
            }
            guard got == want else {
                log("插件载荷校验失败：\(relative)（\(String(got.prefix(12)))… ≠ \(String(want.prefix(12)))…）")
                return false
            }
            checked += 1
        }
        guard checked >= 15 else {
            log("插件载荷清单不完整（只校验了 \(checked) 个文件）。")
            return false
        }
        log("插件载荷校验通过（\(checked) 个文件）。")
        return true
    }

    /// Make sure ADB is up, using the native DUML enabler when needed.
    @discardableResult
    public func pluginAcquireADB() -> Bool {
        adb(["start-server"])
        if pluginHasADBDevice() {
            pluginGrantPersistentADB()
            return true
        }
        guard adbDevices().isEmpty else {
            log("无法确认目标是唯一的 Goggles 3，请断开其他 ADB 设备。")
            return false
        }
        if gogglesUSBPresent() {
            log("眼镜不在 ADB 模式，尝试通过 DUML 打开（一次性、可逆）…")
            _ = enableADB()
            if pluginHasADBDevice() {
                pluginGrantPersistentADB()
                return true
            }
        } else {
            log("等待眼镜以 USB 连接（最多 40 秒）…")
        }
        for _ in 0..<20 {
            Thread.sleep(forTimeInterval: 2)
            if pluginHasADBDevice() {
                pluginGrantPersistentADB()
                return true
            }
            if gogglesUSBPresent() { _ = enableADB() }
        }
        log("没有可用的 ADB 设备。请确认：眼镜已开机、数据线能传数据、DJI Assistant 2 已退出。")
        return false
    }

    /// A runtime may change the USB product descriptor. In that case
    /// require both the G3 product property and the supported build.
    private func pluginHasADBDevice() -> Bool {
        let devices = adbDevices()
        guard devices.count == 1, let row = devices.first else { return false }
        let fields = row.split(whereSeparator: \.isWhitespace)
        guard fields.contains(where: { $0.hasPrefix("usb:") }) else { return false }
        if fields.contains("product:e3t_zv902") { return true }
        guard !fields.contains("product:e3t_zv300") else { return false }
        return pluginShellTrim("getprop ro.product.name") == "e3t_zv902"
            && pluginShellTrim("getprop ro.build.version.incremental") == AnalogRX.requiredBuild
    }

    /// After the visor runtime takes over USB, its own helper can re-grant ADB.
    private func pluginGrantPersistentADB() {
        let helper = "\(AnalogRX.runtimeRoot)/libexec/visor-device-access"
        _ = adbShell("test -x \(helper) && \(helper) persistent >/dev/null 2>&1; true")
    }

    private func pluginWaitForADB(timeout: TimeInterval) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        var lastEnable = Date.distantPast
        while Date() < deadline {
            if pluginHasADBDevice() {
                pluginGrantPersistentADB()
                return true
            }
            if Date().timeIntervalSince(lastEnable) > 25 {
                lastEnable = Date()
                if gogglesUSBPresent() { _ = enableADB() }
            }
            Thread.sleep(forTimeInterval: 2)
        }
        return false
    }

    // MARK: - SELinux

    private func pluginTmpWritable() -> Bool {
        adbShell("(mkdir -p \(AnalogRX.remoteRoot) && touch \(AnalogRX.remoteRoot)/.probe && "
                 + "rm -f \(AnalogRX.remoteRoot)/.probe) >/dev/null 2>&1 && echo PROBE_OK")
            .output.contains("PROBE_OK")
    }

    /// Temporary permissive switch: bundled scanner first, then plain shell paths.
    private func pluginEnsurePermissive() -> Bool {
        if pluginTmpWritable() {
            log("SELinux 已是 permissive（临时目录可写）。")
            return true
        }
        if let python = pythonExecutable() {
            let script = deviceURL.appendingPathComponent("selinux_permissive.py")
            if FileManager.default.fileExists(atPath: script.path) {
                let dry = run(python, [script.path, "--dry-run"], cwd: deviceURL, timeout: 240)
                if dry.output.contains("0x01000100") {
                    log("SELinux 仍是 enforcing，写入内核 selinux_state（临时；重启恢复）…")
                    _ = run(python, [script.path], cwd: deviceURL, timeout: 420) { line in
                        let clean = Self.sanitize(line)
                        if !clean.isEmpty { self.log("  " + clean) }
                    }
                }
            }
        }
        if pluginTmpWritable() { return true }
        for command in ["setenforce 0", "echo 0 > /sys/fs/selinux/enforce"] {
            _ = adbShell(command)
            Thread.sleep(forTimeInterval: 0.6)
            if pluginTmpWritable() {
                log("permissive 已生效（\(command)）。")
                return true
            }
        }
        // Last resort: hardcoded /dev/mem switch for build 38460 — read the
        // 32-bit word first and only write it when it really is our kernel.
        switch pluginSELinuxWord() {
        case AnalogRX.selinuxWordPermissive:
            log("SELinux 内核字已是 permissive，但临时目录仍不可写；按失败处理。")
        case AnalogRX.selinuxWordEnforcing:
            _ = adbShell("busybox devmem 0x17B6649 8 0x00 || /system/bin/devmem 0x17B6649 8 0x00")
            Thread.sleep(forTimeInterval: 0.8)
            if pluginTmpWritable() {
                log("permissive 已生效（devmem，内核字校验通过）。")
                return true
            }
        case nil:
            log("读不到 SELinux 内核字（0x17B6648），拒绝盲目写内核内存。")
        default:
            log("SELinux 内核字与 build 38460 不符，拒绝盲目写内核内存。")
        }
        log("无法把 SELinux 切到 permissive（/data/local/tmp 写不进去）。"
            + "请确认 root ADB 与 fw 01.00.1600，然后重试。")
        return false
    }

    private func pluginRestoreEnforcing() {
        if let python = pythonExecutable() {
            let script = deviceURL.appendingPathComponent("selinux_permissive.py")
            if FileManager.default.fileExists(atPath: script.path) {
                _ = run(python, [script.path, "--restore"], cwd: deviceURL, timeout: 240)
            }
        }
        _ = adbShell("setenforce 1 2>/dev/null; true")
        if pluginSELinuxWord() == AnalogRX.selinuxWordPermissive {
            _ = adbShell("busybox devmem 0x17B6649 8 0x01 || /system/bin/devmem 0x17B6649 8 0x01")
        }
    }

    /// Read the SELinux `enforcing` kernel word (`/dev/mem` 0x17B6648, 32 bit).
    /// Returns nil unless the value is one of the two known build-38460 states.
    private func pluginSELinuxWord() -> UInt32? {
        let output = adbShell("busybox devmem \(AnalogRX.selinuxWordAddress) 32 2>/dev/null "
                              + "|| /system/bin/devmem \(AnalogRX.selinuxWordAddress) 32 2>/dev/null",
                              timeout: 30).output
        for token in output.split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == "\t" }) {
            let text = token.lowercased()
            guard text.hasPrefix("0x"), let value = UInt32(text.dropFirst(2), radix: 16) else { continue }
            if value == AnalogRX.selinuxWordEnforcing || value == AnalogRX.selinuxWordPermissive { return value }
            return nil
        }
        return nil
    }

    // MARK: - Payload push

    private func pluginPushPayload(_ bundle: URL) -> Bool {
        let payload = bundle.appendingPathComponent("payload", isDirectory: true)
        let fm = FileManager.default
        let remote = AnalogRX.remoteRoot
        _ = adbShell("mkdir -p \(remote)/ipk \(remote)/originals \(remote)/vendor/lib64")
        var files: [URL] = []
        files.append(payload.appendingPathComponent("opkg"))
        files.append(payload.appendingPathComponent("opkg.conf"))
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("ipk"), fm: fm))
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("originals"), fm: fm))
        files.append(payload.appendingPathComponent("vendor/default.prop"))
        files.append(contentsOf: sortedContents(payload.appendingPathComponent("vendor/lib64"), fm: fm))
        for file in files {
            let relative = file.path.replacingOccurrences(of: payload.path + "/", with: "")
            log("  推送 \(relative) …")
            guard pluginPush(file, to: "\(remote)/\(relative)") else { return false }
        }
        log("  推送 scripts/device_install.sh …")
        guard pluginPush(bundle.appendingPathComponent("scripts/device_install.sh"),
                       to: "\(remote)/device_install.sh") else { return false }
        _ = adbShell("chmod 755 \(remote)/device_install.sh \(remote)/opkg")
        let check = adbShell("ls -l \(remote)/device_install.sh 2>&1").output
        guard !check.contains("No such file") else {
            log("安装脚本没有落到眼镜上（推送被拦截）。")
            return false
        }
        log("载荷推送完成（\(files.count) 个文件 + 安装脚本）。")
        return true
    }

    private func sortedContents(_ directory: URL, fm: FileManager) -> [URL] {
        let list = (try? fm.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)) ?? []
        return list.sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    /// `adb push` + device-side size check, 3 attempts (same guard as the helper).
    private func pluginPush(_ local: URL, to remote: String, timeout: TimeInterval = 600) -> Bool {
        let want = ((try? FileManager.default.attributesOfItem(atPath: local.path))?[.size] as? NSNumber)?.intValue ?? 0
        for attempt in 1...3 {
            let result = adb(["push", local.path, remote], timeout: timeout)
            if result.status == 0 {
                let got = Int(pluginShellTrim("wc -c < \(remote) 2>/dev/null")) ?? -1
                if want == 0 || got == want { return true }
                log("  推送后大小不符（\(got) ≠ \(want)），重试 \(attempt)/3…")
            } else {
                let tail = result.output.trimmingCharacters(in: .whitespacesAndNewlines)
                log("  推送失败（\(String(tail.suffix(140)))），重试 \(attempt)/3…")
            }
            Thread.sleep(forTimeInterval: 1.5)
        }
        return false
    }

    // MARK: - Small helpers

    private func pluginShellTrim(_ command: String, timeout: TimeInterval = 60) -> String {
        adbShell(command, timeout: timeout).output.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func pluginBattery() -> Int? {
        let dumpsys = adbShell("dumpsys battery 2>/dev/null | grep -m1 'level:'", timeout: 30).output
        if let range = dumpsys.range(of: "level:") {
            let digits = dumpsys[range.upperBound...].trimmingCharacters(in: .whitespacesAndNewlines)
                .prefix(while: { $0.isNumber })
            if let value = Int(digits) { return value }
        }
        let capacity = adbShell("cat /sys/class/power_supply/*/capacity 2>/dev/null | head -1", timeout: 30).output
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return Int(capacity.prefix(while: { $0.isNumber }))
    }

    static func pluginTimestamp() -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone.current
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        return formatter.string(from: Date())
    }

    static func pluginSHA256(_ url: URL) -> String? {
        guard let stream = InputStream(url: url) else { return nil }
        stream.open()
        defer { stream.close() }
        var hasher = SHA256()
        let bufferSize = 1 << 20
        var buffer = [UInt8](repeating: 0, count: bufferSize)
        while stream.hasBytesAvailable {
            let read = stream.read(&buffer, maxLength: bufferSize)
            if read <= 0 { break }
            hasher.update(data: Data(buffer[0..<read]))
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// `pluginloaderctl` returns `{"v":1,"id":N,"ok":true,"result":{...}}`.
    static func pluginParseStatus(_ text: String, into status: inout AnalogRXStatus) {
        guard let start = text.firstIndex(of: "{"),
              let end = text.lastIndex(of: "}"), start < end,
              let data = String(text[start...end]).data(using: .utf8),
              let object = try? JSONSerialization.jsonObject(with: data),
              let root = object as? [String: Any] else { return }
        let body = (root["result"] as? [String: Any]) ?? root
        func flag(_ key: String) -> Bool? {
            if let value = body[key] as? Bool { return value }
            if let value = body[key] as? NSNumber { return value.boolValue }
            return nil
        }
        status.selected = flag("selected") ?? status.selected
        status.active = flag("analog_active") ?? status.active
        status.workerRunning = flag("worker_running") ?? status.workerRunning
        if let phase = body["phase"] as? String { status.phase = phase }
        if let configuration = body["configuration"] as? [String: Any],
           let frequency = configuration["frequency_mhz"] as? NSNumber {
            status.frequencyMHz = frequency.intValue
        } else if let frequency = body["frequency_mhz"] as? NSNumber {
            status.frequencyMHz = frequency.intValue
        }
    }
}

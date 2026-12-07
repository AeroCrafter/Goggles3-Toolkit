import AppKit
import SwiftUI

/// Guided microSD FCC/HAM flow.  The goggles' su domain cannot write the
/// card mount, so the reliable path is: power off, remove card, write the
/// zero-byte `ham_cfg_support` from macOS, eject, reinsert, boot.
struct FCCWizardView: View {
    @ObservedObject var model: AnalogPanelModel
    @Environment(\.dismiss) private var dismiss

    @State private var step = 0
    @State private var volumes: [URL] = []
    @State private var selected: URL?
    @State private var message: String?
    @State private var busy = false

    private let accent = Color(red: 0.34, green: 0.83, blue: 0.73)
    private let totalSteps = 5

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .firstTextBaseline) {
                Text("FCC / HAM 解锁向导")
                    .font(.title2.bold())
                Spacer()
                Text("第 \(step + 1) / \(totalSteps) 步")
                    .font(.callout.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            ProgressView(value: Double(step + 1), total: Double(totalSteps))
                .tint(accent)

            Group {
                switch step {
                case 0: stepPowerOff
                case 1: stepInsertCard
                case 2: stepWrite
                case 3: stepEject
                default: stepBoot
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            if let message {
                Text(message)
                    .font(.callout)
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 0)
            HStack(spacing: 10) {
                Button("取消") { dismiss() }
                Spacer()
                if step > 0 && step < 4 {
                    Button("上一步") {
                        message = nil
                        step -= 1
                        if step == 1 { refreshVolumes() }
                    }
                }
                if step == 3 {
                    Button("我已在 Finder 推出") { step = 4; message = nil }
                }
                Button(primaryTitle) { advance() }
                    .buttonStyle(.borderedProminent)
                    .disabled(primaryDisabled)
            }
        }
        .padding(24)
        .frame(minWidth: 640, minHeight: 460)
        .onAppear { refreshVolumes() }
    }

    private var stepPowerOff: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("先给眼镜断电，取出 microSD 卡", systemImage: "power")
                .font(.headline)
            Text("请先把 Goggles 3 关机。按住 microSD 卡轻按弹出，再取出。不要在开机、录制或正在刷写模拟接收时拔卡。")
                .foregroundStyle(.secondary)
            Text("取卡后，下一步把卡插到 Mac。")
                .foregroundStyle(.secondary)
        }
    }

    private var stepInsertCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("把卡插到 Mac", systemImage: "sdcard")
                .font(.headline)
            Text("用读卡器把 microSD 卡插到 Mac，等 Finder 侧边栏出现这个卷。")
                .foregroundStyle(.secondary)
            Text("如果眼镜已经通过 USB 导出存储，Mac 侧边栏会直接出现眼镜的 SD 卷（如 /Volumes/1），选它即可，不用拔卡。")
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("重新检测", systemImage: "arrow.clockwise") { refreshVolumes() }
                    .controlSize(.small)
                if volumes.isEmpty {
                    Text("尚未检测到可移动卷")
                        .font(.callout)
                        .foregroundStyle(.orange)
                }
            }
            if !volumes.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(volumes, id: \.self) { url in
                        Button {
                            selected = url
                        } label: {
                            HStack(spacing: 8) {
                                Image(systemName: selected == url ? "largecircle.fill.circle" : "circle")
                                    .foregroundStyle(selected == url ? accent : Color.secondary)
                                Text(url.lastPathComponent).font(.callout.weight(.medium))
                                Text(url.path)
                                    .font(.caption.monospaced())
                                    .foregroundStyle(.secondary)
                                Spacer()
                            }
                            .padding(8)
                            .background(selected == url ? accent.opacity(0.12) : Color.clear)
                            .clipShape(RoundedRectangle(cornerRadius: 7))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            Text("提示：如果 Mac 只读挂载了卡，先在「磁盘工具」里启用写入；换一个读卡器也常常能解决。")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var stepWrite: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("写入 FCC 解锁文件", systemImage: "doc.badge.plus")
                .font(.headline)
            Text("App 会在卡根目录创建一个 0 字节文件：")
                .foregroundStyle(.secondary)
            Text("ham_cfg_support")
                .font(.system(.body, design: .monospaced).weight(.semibold))
            Text("不要改名、不要加扩展名、不要写入内容。G3 会在开机时尝试读取；部分 v01.00.1000 之后的固件可能忽略它，写入后请实测。")
                .foregroundStyle(.secondary)
            if let selected {
                Text("目标：\(selected.path)/ham_cfg_support")
                    .font(.caption.monospaced())
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                    .truncationMode(.middle)
                Button("移除 CE 覆盖（crackconfig）") {
                    Task { _ = await model.removeCECrackConfig(selected) }
                }
                .controlSize(.small)
                Text("如果卡根目录有 crackconfig（EU/CE 覆盖），它会把眼镜锁回 CE；FCC 用户请先移除。")
                    .font(.caption2)
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var stepEject: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("推出 SD 卡", systemImage: "eject")
                .font(.headline)
            Text("文件已写入。请先在 Finder 里推出卡（或点下面的「推出 SD 卡」），再物理拔出。")
                .foregroundStyle(.secondary)
            Text("直接拔卡可能让 macOS 缓存没写回，导致眼镜读不到文件。")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var stepBoot: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("插回眼镜并开机", systemImage: "eyeglasses")
                .font(.headline)
            Text("把卡插回 Goggles 3，装好电池并开机。FCC 文件留在卡上；若固件读取它，重启后会保持开启，否则需要另找持久化入口。")
                .foregroundStyle(.secondary)
            Divider()
            Text("验证：主菜单 → Transmission（图传）→ Pilot → Channel Mode → Manual；FCC 下 40 MHz / 60 MHz 应能看到 3 个频道。")
                .font(.callout.weight(.medium))
            Text("如果重启后仍只有 CE 频道，说明当前固件没有读取这个文件（社区反馈 v1000 之后部分版本会失效），把结果告诉我，我再走国家码 / SDR 那条路。")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var primaryTitle: String {
        switch step {
        case 0: "已取出，下一步"
        case 1: "使用这张卡，下一步"
        case 2: "写入文件"
        case 3: "推出 SD 卡"
        default: "完成"
        }
    }

    private var primaryDisabled: Bool {
        if busy { return true }
        if step == 1 && selected == nil { return true }
        return false
    }

    private func advance() {
        switch step {
        case 0:
            step = 1
            refreshVolumes()
        case 1:
            guard selected != nil else { return }
            step = 2
        case 2:
            guard let selected else { return }
            busy = true
            message = nil
            Task {
                let ok = await model.writeFCC(to: selected)
                await MainActor.run {
                    busy = false
                    if ok {
                        message = "写入成功，文件为 0 字节。"
                        step = 3
                    } else {
                        message = "写入失败。请确认卡可写、卷没有只读挂载，或换一个读卡器。"
                    }
                }
            }
        case 3:
            guard let selected else { step = 4; return }
            busy = true
            message = nil
            Task {
                let ok = await model.ejectVolume(selected)
                await MainActor.run {
                    busy = false
                    if ok {
                        step = 4
                    } else {
                        message = "自动推出失败，请在 Finder 中手动推出后点「我已在 Finder 推出」。"
                    }
                }
            }
        default:
            model.armFCCMarker()
            dismiss()
        }
    }

    private func refreshVolumes() {
        volumes = model.removableVolumes()
        if selected == nil || !volumes.contains(selected!) {
            selected = volumes.first
        }
    }
}

import AnalogVideo
import Testing
import Foundation

private enum Television: CaseIterable, Sendable {
    case pal, ntsc

    var standard: G3AnalogStandard { self == .pal ? G3_ANALOG_PAL : G3_ANALOG_NTSC }
    var horizontalRate: Double { self == .pal ? 15_625 : 15_750 * 1_000.0 / 1_001 }
    var linesPerField: Double { self == .pal ? 312.5 : 262.5 }
    var verticalPulses: Int { self == .pal ? 5 : 6 }
    var activeLines: Int { self == .pal ? 288 : 240 }
}

private final class FieldCapture {
    var dimensions: (Int, Int) = (0, 0)
    var fields: [[UInt8]] = []
}

private func collectField(
    _ luma: UnsafePointer<UInt8>?, _ width: Int, _ height: Int, _ context: UnsafeMutableRawPointer?
) {
    guard let luma, let context else { return }
    let capture = Unmanaged<FieldCapture>.fromOpaque(context).takeUnretainedValue()
    capture.dimensions = (width, height)
    capture.fields.append(Array(UnsafeBufferPointer(start: luma, count: width * height)))
}

@Test(arguments: Television.allCases, [UInt32(10_000_000), UInt32(20_000_000)])
private func recoversRealLineAndFieldTimingFromFM(_ tv: Television, rate: UInt32) throws {
    let capture = FieldCapture()
    let inverted = tv == .ntsc
    let instance = g3_analog_create(
        tv.standard, rate, inverted, collectField, Unmanaged.passUnretained(capture).toOpaque()
    )
    let decoder = try #require(instance)
    defer { g3_analog_destroy(decoder) }

    let iq = testIQ(tv, rate: Double(rate), inverted: inverted)
    iq.withUnsafeBufferPointer { buffer in
        // Odd reads model piping bytes from an SDR without alignment guarantees.
        for offset in stride(from: 0, to: buffer.count, by: 65_535) {
            g3_analog_feed(decoder, buffer.baseAddress!.advanced(by: offset), min(65_535, buffer.count - offset))
        }
    }

    #expect(capture.dimensions.0 == 720)
    #expect(capture.dimensions.1 == tv.activeLines)
    #expect(capture.fields.count >= 2)
    let field = try #require(capture.fields.last)
    let centerRow = (tv.activeLines / 2) * 720
    #expect((45...80).contains(field[centerRow + 100]))
    #expect((175...220).contains(field[centerRow + 580]))
    // The generator burns a bright mark into the wave before FM modulation.
    #expect(field[50 * 720 + 155] > 200)
    #expect(field[100 * 720 + 155] < 80)
}

@Test private func ignoresAnUnmodulatedCarrier() throws {
    let capture = FieldCapture()
    let instance = g3_analog_create(
        G3_ANALOG_PAL, 20_000_000, false, collectField, Unmanaged.passUnretained(capture).toOpaque()
    )
    let decoder = try #require(instance)
    defer { g3_analog_destroy(decoder) }
    let cycle: [Int8] = [100, 0, 0, 100, -100, 0, 0, -100]
    let iq = Array(repeating: cycle, count: 180_000).flatMap { $0 }
    iq.withUnsafeBufferPointer { g3_analog_feed(decoder, $0.baseAddress, $0.count) }
    #expect(capture.fields.isEmpty)
}

private func testIQ(_ tv: Television, rate: Double, inverted: Bool) -> [Int8] {
    let samplesPerLine = rate / tv.horizontalRate
    let samplesPerField = samplesPerLine * tv.linesPerField
    let firstRegularLine = Double(3 * tv.verticalPulses) / 2
    let count = Int(ceil(samplesPerField * 4))
    let activeStart = tv == .pal ? 10.5 : 9.5
    let topBlank = tv == .pal ? 14 : 11
    var output: [Int8] = []
    output.reserveCapacity(count * 2)
    var phase = 0.0

    for index in 0..<count {
        let inField = Double(index).truncatingRemainder(dividingBy: samplesPerField) / samplesPerLine
        let halfLine = Int(inField * 2)
        var video = 0.0
        if inField < firstRegularLine {
            let syncWidth = (tv.verticalPulses..<(tv.verticalPulses * 2)).contains(halfLine) ? 27.0 : 2.35
            let microseconds = (inField - Double(halfLine) / 2) * 1_000_000 / tv.horizontalRate
            if microseconds < syncWidth { video = -0.3 }
        } else {
            let lines = inField - firstRegularLine
            let line = Int(lines)
            let microseconds = (lines - Double(line)) * 1_000_000 / tv.horizontalRate
            let activeLine = line - topBlank
            if microseconds < 4.7 {
                video = -0.3
            } else if (0..<tv.activeLines).contains(activeLine), microseconds >= activeStart, microseconds < activeStart + 52 {
                let x = (microseconds - activeStart) / 52
                video = x < 0.5 ? 0.15 : 0.58
                if (35..<70).contains(activeLine), (0.18..<0.26).contains(x) { video = 0.69 }
            }
        }

        let deviation = (inverted ? -1.0 : 1.0) * 4_000_000 * video
        phase += 2 * .pi * (900_000 + deviation) / rate
        if phase > 2 * .pi { phase -= 2 * .pi }
        if phase < -2 * .pi { phase += 2 * .pi }
        output.append(Int8((105 * cos(phase)).rounded()))
        output.append(Int8((105 * sin(phase)).rounded()))
    }
    return output
}

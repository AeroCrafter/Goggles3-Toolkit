import AVFoundation
import Foundation
import Testing
@testable import GogglesVideo

@Test func finalizesAPlayableMP4InTheConfiguredFolder() async throws {
    let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: folder) }

    let recorder = VideoRecorder(width: 64, height: 64)
    try recorder.start(in: folder)
    for index in 0..<12 {
        let pixels = Data(repeating: UInt8(index * 10), count: 64 * 64 * 4)
        recorder.append(pixels, at: CMTime(value: Int64(index), timescale: 30))
        try await Task.sleep(for: .milliseconds(16))
    }
    let result = await withCheckedContinuation { continuation in
        recorder.finish { continuation.resume(returning: $0) }
    }
    let file = try result.get()
    #expect(file.deletingLastPathComponent().standardizedFileURL == folder.standardizedFileURL)
    #expect(file.pathExtension == "mp4")

    let asset = AVURLAsset(url: file)
    let duration = try await asset.load(.duration)
    let video = try await asset.loadTracks(withMediaType: .video)
    #expect(duration.seconds > 0)
    #expect(video.count == 1)
}

@Test func anEmptyRecordingLeavesNoPartialFile() async throws {
    let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: folder) }

    let recorder = VideoRecorder(width: 64, height: 64)
    try recorder.start(in: folder)
    let result = await withCheckedContinuation { continuation in
        recorder.finish { continuation.resume(returning: $0) }
    }
    #expect(throws: RecordingError.noFrames) { try result.get() }
    #expect(try FileManager.default.contentsOfDirectory(atPath: folder.path).isEmpty)
}

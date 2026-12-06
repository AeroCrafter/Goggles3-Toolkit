import Foundation

public struct RawFrameReader {
    private let bytesPerFrame: Int
    private var partialFrame: Data

    public init(bytesPerFrame: Int) {
        precondition(bytesPerFrame > 0)
        self.bytesPerFrame = bytesPerFrame
        partialFrame = Data(capacity: bytesPerFrame)
    }

    public mutating func receive(_ chunk: Data) -> [Data] {
        var frames: [Data] = []
        var cursor = chunk.startIndex
        while cursor < chunk.endIndex {
            let end = cursor + min(bytesPerFrame - partialFrame.count, chunk.endIndex - cursor)
            partialFrame.append(chunk[cursor..<end])
            cursor = end
            if partialFrame.count == bytesPerFrame {
                frames.append(partialFrame)
                partialFrame = Data(capacity: bytesPerFrame)
            }
        }
        return frames
    }
}

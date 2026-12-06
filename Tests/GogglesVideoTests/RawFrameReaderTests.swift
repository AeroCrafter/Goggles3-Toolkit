import Foundation
import Testing
@testable import GogglesVideo

@Test func waitsForACompletePixelFrame() {
    var reader = RawFrameReader(bytesPerFrame: 4)
    #expect(reader.receive(Data([1])).isEmpty)
    #expect(reader.receive(Data([2, 3])).isEmpty)
    #expect(reader.receive(Data([4])) == [Data([1, 2, 3, 4])])
}

@Test func keepsTheUnfinishedFrameAfterAReadWithMultipleFrames() {
    var reader = RawFrameReader(bytesPerFrame: 2)
    #expect(reader.receive(Data([1, 2, 3, 4, 5])) == [Data([1, 2]), Data([3, 4])])
    #expect(reader.receive(Data()) == [])
    #expect(reader.receive(Data([6])) == [Data([5, 6])])
}

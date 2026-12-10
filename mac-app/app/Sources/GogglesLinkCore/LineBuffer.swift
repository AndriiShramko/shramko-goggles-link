import Foundation

/// Turns the chunks a pipe delivers into whole lines. A chunk can end in the middle of a line
/// (or of a UTF-8 character), so bytes are kept until their newline arrives.
public struct LineBuffer: Equatable, Sendable {
    public static let maxPendingBytes = 1_048_576   // a "line" beyond 1 MB is not a protocol line

    private let pending: Data

    public init() {
        self.pending = Data()
    }

    private init(pending: Data) {
        self.pending = pending
    }

    /// The complete lines in `pending + chunk` and the buffer holding what is left.
    public func appending(_ chunk: Data) -> (lines: [String], buffer: LineBuffer) {
        let newline = UInt8(ascii: "\n")
        let all = pending + chunk
        guard let lastNewline = all.lastIndex(of: newline) else {
            let kept = all.count > Self.maxPendingBytes ? Data() : all
            return ([], LineBuffer(pending: kept))
        }
        let complete = all[all.startIndex..<lastNewline]
        let rest = all[all.index(after: lastNewline)...]
        let lines = complete.split(separator: newline, omittingEmptySubsequences: true)
            .map { String(decoding: $0, as: UTF8.self) }
        return (lines, LineBuffer(pending: Data(rest)))
    }

    /// What is left when the stream ends without a final newline.
    public var remainder: String? {
        pending.isEmpty ? nil : String(decoding: pending, as: UTF8.self)
    }
}

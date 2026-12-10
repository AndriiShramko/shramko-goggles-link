import Foundation

/// Writes a short text ("100 FPS") into the corner of an NV12 picture: white 5x7 dot letters on a
/// black field. Works on the raw planes, so the capture helper needs no drawing framework.
public enum FrameStamp {
    /// One plane of a picture in memory.
    public struct Plane {
        public let bytes: UnsafeMutablePointer<UInt8>
        public let bytesPerRow: Int
        public let rows: Int

        public init(bytes: UnsafeMutablePointer<UInt8>, bytesPerRow: Int, rows: Int) {
            self.bytes = bytes
            self.bytesPerRow = bytesPerRow
            self.rows = rows
        }
    }

    public static let margin = 24
    public static let padding = 8
    public static let dot = 4
    static let glyphWidth = 5
    static let glyphHeight = 7
    static let black: UInt8 = 16        // video range
    static let white: UInt8 = 235
    static let neutral: UInt8 = 128     // no colour

    /// Rows of each letter, top to bottom; the lowest 5 bits are the dots, left to right.
    static let glyphs: [Character: [UInt8]] = [
        "0": [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E], "1": [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
        "2": [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F], "3": [0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E],
        "4": [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02], "5": [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
        "6": [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E], "7": [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
        "8": [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E], "9": [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
        "F": [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10], "P": [0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10],
        "S": [0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E], " ": [0, 0, 0, 0, 0, 0, 0],
    ]

    /// Width and height of the field for `text`, in picture pixels.
    public static func fieldSize(for text: String) -> (width: Int, height: Int) {
        let letters = max(text.count, 1)
        return (2 * padding + (letters * (glyphWidth + 1) - 1) * dot, 2 * padding + glyphHeight * dot)
    }

    /// Draws `text` into the top left corner. A picture too small for the field is left alone;
    /// letters without a glyph stay blank.
    /// - Parameters:
    ///   - luma: the brightness plane (one byte per pixel).
    ///   - chroma: the colour plane of NV12 (two bytes per 2x2 pixels), made neutral under the field.
    public static func draw(_ text: String, luma: Plane, chroma: Plane?) {
        let field = fieldSize(for: text)
        guard margin + field.width <= luma.bytesPerRow, margin + field.height <= luma.rows else { return }
        fill(luma, x: margin, y: margin, width: field.width, height: field.height, with: black)
        if let chroma, margin + field.width <= chroma.bytesPerRow, (margin + field.height + 1) / 2 <= chroma.rows {
            fill(chroma, x: margin & ~1, y: margin / 2, width: field.width + 1,
                 height: (field.height + 1) / 2, with: neutral)
        }
        for (index, letter) in text.enumerated() {
            let left = margin + padding + index * (glyphWidth + 1) * dot
            drawGlyph(glyphs[letter] ?? [], luma, left: left, top: margin + padding)
        }
    }

    private static func drawGlyph(_ rows: [UInt8], _ plane: Plane, left: Int, top: Int) {
        for (row, bits) in rows.enumerated() {
            for column in 0..<glyphWidth where bits & (1 << (glyphWidth - 1 - column)) != 0 {
                fill(plane, x: left + column * dot, y: top + row * dot, width: dot, height: dot, with: white)
            }
        }
    }

    private static func fill(_ plane: Plane, x: Int, y: Int, width: Int, height: Int, with value: UInt8) {
        let last = min(x + width, plane.bytesPerRow)
        guard x >= 0, y >= 0, x < last else { return }
        for row in y..<min(y + height, plane.rows) {
            (plane.bytes + row * plane.bytesPerRow + x).update(repeating: value, count: last - x)
        }
    }
}

// Makes the app icon from the artwork and writes it as an .iconset folder (PNG files in the sizes
// macOS wants).
//
//     swift scripts/make_icon.swift app/Resources/icon-artwork.jpg build/AppIcon.iconset
//     iconutil -c icns build/AppIcon.iconset -o app/Resources/AppIcon.icns
//
// The artwork is a picture of a red tile with white goggles on a light background. This script finds
// the tile, puts it on Apple's icon grid (an 824 pt tile on a 1024 pt canvas, transparent around it)
// and gives it the rounded corners and the soft shadow of a macOS icon.
// Part of Goggles Link for Mac (AGPL-3.0-or-later).
import AppKit

let canvas: CGFloat = 1024
let tile = CGRect(x: 100, y: 100, width: 824, height: 824)
let tileCorner: CGFloat = 186
/// The artwork's tile is drawn this much larger than ours, so its own (rounder) corners and soft
/// edge fall outside our shape.
let overscan: CGFloat = 1.05
let scanStep = 4
let sizes: [(points: Int, scale: Int)] = [(16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2),
                                          (256, 1), (256, 2), (512, 1), (512, 2)]

struct IconError: Error, CustomStringConvertible {
    let description: String
}

func isTileRed(_ color: NSColor) -> Bool {
    color.redComponent > 0.6 && color.greenComponent < 0.35 && color.blueComponent < 0.35
}

/// The tile in the artwork: the box around its red pixels, in pixels from the top left.
func tileBounds(in bitmap: NSBitmapImageRep) throws -> CGRect {
    var minX = Int.max, minY = Int.max, maxX = Int.min, maxY = Int.min
    for y in stride(from: 0, to: bitmap.pixelsHigh, by: scanStep) {
        for x in stride(from: 0, to: bitmap.pixelsWide, by: scanStep) {
            guard let color = bitmap.colorAt(x: x, y: y)?.usingColorSpace(.sRGB), isTileRed(color) else { continue }
            minX = min(minX, x); maxX = max(maxX, x)
            minY = min(minY, y); maxY = max(maxY, y)
        }
    }
    guard maxX > minX, maxY > minY else { throw IconError(description: "no red tile found in the artwork") }
    return CGRect(x: minX, y: minY, width: maxX - minX, height: maxY - minY)
}

func drawIcon(in context: CGContext, artwork: CGImage, red: CGColor) {
    let shape = CGPath(roundedRect: tile, cornerWidth: tileCorner, cornerHeight: tileCorner, transform: nil)
    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -10), blur: 24,
                      color: CGColor(srgbRed: 0, green: 0, blue: 0, alpha: 0.28))
    context.addPath(shape)
    context.setFillColor(red)
    context.fillPath()
    context.restoreGState()

    context.saveGState()
    context.addPath(shape)
    context.clip()
    context.interpolationQuality = .high
    let grow = tile.width * (overscan - 1) / 2
    context.draw(artwork, in: tile.insetBy(dx: -grow, dy: -grow))
    context.restoreGState()
}

func png(pixels: Int, artwork: CGImage, red: CGColor) throws -> Data {
    guard let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
                                        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)?
            .retagging(with: .sRGB),
          let graphics = NSGraphicsContext(bitmapImageRep: bitmap) else {
        throw IconError(description: "could not make a \(pixels) px bitmap")
    }
    graphics.cgContext.scaleBy(x: CGFloat(pixels) / canvas, y: CGFloat(pixels) / canvas)
    drawIcon(in: graphics.cgContext, artwork: artwork, red: red)
    guard let data = bitmap.representation(using: .png, properties: [:]) else {
        throw IconError(description: "could not encode the \(pixels) px icon")
    }
    return data
}

func run(artworkPath: String, folderPath: String) throws {
    guard let data = FileManager.default.contents(atPath: artworkPath),
          let bitmap = NSBitmapImageRep(data: data), let whole = bitmap.cgImage else {
        throw IconError(description: "cannot read the artwork: \(artworkPath)")
    }
    let bounds = try tileBounds(in: bitmap)
    guard let artwork = whole.cropping(to: bounds),
          let sample = bitmap.colorAt(x: Int(bounds.midX), y: Int(bounds.minY) + Int(bounds.height) / 8)?
            .usingColorSpace(.sRGB) else {
        throw IconError(description: "cannot cut the tile out of the artwork")
    }
    let folder = URL(fileURLWithPath: folderPath)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    for size in sizes {
        let suffix = size.scale == 2 ? "@2x" : ""
        let file = folder.appendingPathComponent("icon_\(size.points)x\(size.points)\(suffix).png")
        try png(pixels: size.points * size.scale, artwork: artwork, red: sample.cgColor).write(to: file)
    }
}

guard CommandLine.arguments.count == 3 else {
    FileHandle.standardError.write(Data("usage: make_icon.swift ARTWORK OUTPUT.iconset\n".utf8))
    exit(2)
}
do {
    try run(artworkPath: CommandLine.arguments[1], folderPath: CommandLine.arguments[2])
} catch {
    FileHandle.standardError.write(Data("could not make the icon: \(error)\n".utf8))
    exit(1)
}

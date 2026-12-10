import SwiftUI

/// Sizes, colours and building blocks every part of the window shares: a warm paper background,
/// soft cards, small chips and one accent colour that is used sparingly.
enum Theme {
    static let windowWidth: CGFloat = 640
    static let margin: CGFloat = 24
    static let spacing: CGFloat = 16
    static let panelCorner: CGFloat = 16
    static let panelPadding: CGFloat = 14
    static let cardPadding: CGFloat = 12
    /// Width of the picture inside the main card.
    static let previewWidth = windowWidth - 2 * margin - 2 * cardPadding

    static let background = dynamic(light: NSColor(red: 0.980, green: 0.976, blue: 0.961, alpha: 1),
                                    dark: NSColor(red: 0.149, green: 0.149, blue: 0.141, alpha: 1))
    static let card = dynamic(light: .white, dark: NSColor(red: 0.188, green: 0.188, blue: 0.180, alpha: 1))
    /// The chosen one of two tabs: it must stand out from the bar it lies in, dark too.
    static let chosenTab = dynamic(light: .white, dark: NSColor(red: 0.298, green: 0.298, blue: 0.286, alpha: 1))
    /// The one accent, used for the status only.
    static let accent = Color(red: 0.851, green: 0.467, blue: 0.341)
    /// The main button: black on the light window, white on the dark one. Its text takes `background`.
    static let ink = Color.primary
    static let chipFill = Color.primary.opacity(0.06)
    static let hairline = Color.primary.opacity(0.10)
    static let headline = Font.system(size: 26, weight: .regular, design: .serif)
    static let upstreamURL = URL(string: "https://github.com/AndriiShramko/shramko-goggles-link")
    /// Who made the Mac app.
    static let authorURL = URL(string: "https://github.com/swissgenfpv/goggles-link-mac")
    /// Where people can support the author of the Mac app.
    static let supportURL = URL(string: "https://ko-fi.com/swissgenfpv")

    private static func dynamic(light: NSColor, dark: NSColor) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? dark : light
        })
    }
}

private struct Panel: ViewModifier {
    let tint: Color?
    let padding: CGFloat

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.panelCorner, style: .continuous)
        content
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(tint.map { AnyShapeStyle($0.opacity(0.12)) } ?? AnyShapeStyle(Theme.card), in: shape)
            .overlay(shape.strokeBorder(tint.map { $0.opacity(0.25) } ?? Theme.hairline))
            .shadow(color: .black.opacity(tint == nil ? 0.04 : 0), radius: 8, y: 2)
    }
}

extension View {
    /// A soft card that groups content. With a tint it becomes a notice in that colour.
    func panel(tint: Color? = nil, padding: CGFloat = Theme.panelPadding) -> some View {
        modifier(Panel(tint: tint, padding: padding))
    }
}

/// The face of a chip: a small rounded label that opens a menu or a popover.
struct ChipLabel: View {
    let symbol: String
    var text: String?
    var showsChevron = true
    /// Longer names (a monitor's) are cut in the middle at this width.
    var maxTextWidth: CGFloat = .infinity

    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: symbol).foregroundStyle(.secondary)
            if let text {
                Text(text).lineLimit(1).truncationMode(.middle)
                    .frame(maxWidth: maxTextWidth)
            }
            if showsChevron {
                Image(systemName: "chevron.down").font(.system(size: 8, weight: .bold)).foregroundStyle(.tertiary)
            }
        }
        .font(.callout)
        .padding(.horizontal, 10)
        .frame(height: 30)
        .background(Theme.chipFill, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
        .contentShape(Rectangle())
    }
}

/// The compact main action at the end of the bar. It keeps its colour while the window is not in
/// front (the system's prominent style turns grey there).
struct ActionButtonStyle: ButtonStyle {
    let fill: Color

    func makeBody(configuration: Configuration) -> some View {
        Face(configuration: configuration, fill: fill)
    }

    private struct Face: View {
        let configuration: Configuration
        let fill: Color
        @Environment(\.isEnabled) private var isEnabled

        var body: some View {
            configuration.label
                .font(.callout.weight(.semibold))
                .foregroundStyle(Theme.background)
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 16)
                .frame(height: 30)
                .background(fill.opacity(isEnabled ? 1 : 0.4), in: RoundedRectangle(cornerRadius: 9, style: .continuous))
                .opacity(configuration.isPressed ? 0.8 : 1)
                .animation(.snappy(duration: 0.15), value: configuration.isPressed)
        }
    }
}

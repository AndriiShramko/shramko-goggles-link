import SwiftUI

/// Shown once before anything is sent to the goggles: what the program does there, in plain words.
struct ConsentView: View {
    let onAccept: () -> Void

    private static let width: CGFloat = 460

    private static let points: [(symbol: String, text: String)] = [
        ("key.fill", String(localized: """
            The app switches the goggles into the manufacturer's service mode (ADB with root rights). \
            It stays active until the goggles are switched off.
            """)),
        ("lock.open.fill", String(localized: """
            While streaming, a protection feature of the goggles (SELinux) is temporarily relaxed. \
            It is restored when you stop.
            """)),
        ("square.and.arrow.down.fill", String(localized: """
            A small receiver program is copied to /vendor/natartos on the goggles. It stays there, \
            but only starts through this app and can be removed again from the menu.
            """)),
        ("exclamationmark.shield.fill", String(localized: """
            Unofficial and not supported by DJI. Modifications like this may affect warranty claims. \
            Use at your own risk, without warranty (AGPL-3.0).
            """)),
        ("checkmark.seal.fill", String(localized: """
            DJI Goggles 3 only. Other DJI devices are detected and left untouched. The app goes online \
            only when you open the list of people, to load the newest one.
            """)),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Before you start").font(.title2.weight(.semibold))
            Text("""
                Shramko Goggles Link shows your Mac screen in the DJI Goggles 3 over USB. To do this, \
                it modifies the goggles:
                """)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Self.points, id: \.text) { point in
                HStack(alignment: .top, spacing: 10) {
                    Image(systemName: point.symbol).frame(width: 20).foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                    Text(point.text).font(.callout).fixedSize(horizontal: false, vertical: true)
                }
            }
            Text("When in doubt, switch the goggles off and on again.")
                .font(.callout.weight(.medium))
            HStack {
                Button("Quit") { NSApplication.shared.terminate(nil) }
                Spacer()
                Button("Understood, continue", action: onAccept)
                    .buttonStyle(.borderedProminent)
                    .keyboardShortcut(.defaultAction)
            }
            .padding(.top, 6)
        }
        .padding(24)
        .frame(width: Self.width)
        .interactiveDismissDisabled()
    }
}

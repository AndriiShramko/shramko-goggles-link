import GogglesLinkCore
import SwiftUI

/// Who built this, and how to join them. The names and lines come from the project's own list
/// (`Community`) and are shown as they are: plain text, in English.
struct PeopleSheet: View {
    let title: String
    let community: Community?
    let onClose: () -> Void
    /// How high the sheet may get; nil = as high as the screen has room for.
    var mostHeight: CGFloat?

    private static let size = CGSize(width: 520, height: 640)
    private static let leastHeight: CGFloat = 480
    private static let titleBar: CGFloat = 28

    /// On a small screen the list gets shorter: the doors above it and "Done" under it stay in sight.
    private var height: CGFloat {
        if let mostHeight { return min(Self.size.height, mostHeight) }
        guard let screen = NSScreen.main else { return Self.size.height }
        return min(Self.size.height, max(screen.visibleFrame.height - Self.titleBar, Self.leastHeight))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: title).font(Theme.headline)
                Text("Everyone here started with one small thing. You do not have to be a programmer.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle(text: "Join in")
                DoorGrid {
                    GridRow {
                        DoorCard(title: "Start here", detail: "With your own AI agent, no programming needed",
                                 link: .startHere)
                        DoorCard(title: "Mac tasks", detail: "Everything about the Mac in one place", link: .macTasks)
                    }
                    GridRow {
                        DoorCard(title: "How to contribute", detail: "How your change gets in", link: .contributing)
                        DoorCard(title: "Roadmap", detail: "What you can take next", link: .roadmap)
                    }
                    GridRow {
                        DoorCard(title: "Discord", detail: "Ask, show your flight, meet the other pilots",
                                 link: .discord, hint: "Opens in your browser")
                            .gridCellColumns(2)
                    }
                }
            }
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text("In alphabetical order, not a ranking.").foregroundStyle(.secondary)
                Spacer(minLength: 8)
                Link("Who did how much: on GitHub", destination: ProjectLink.ranking.url)
            }
            .font(.caption)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 2) {
                    PersonRow(
                        name: MacAppAuthor.name,
                        what: String(localized: "Made the Mac app: this window, the live preview and its own screen capture"),
                        url: Theme.authorURL, isAuthor: true)
                    if let community {
                        PersonRow(name: community.author.name, what: community.author.about, url: community.author.url,
                                  isAuthor: true)
                        ForEach(Array(community.peopleBesideMacAuthor.enumerated()), id: \.offset) { _, person in
                            PersonRow(name: person.name, what: person.what, url: person.url)
                        }
                    }
                }
                .padding(8)
            }
            .background(Theme.card, in: RoundedRectangle(cornerRadius: Theme.panelCorner, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: Theme.panelCorner, style: .continuous).strokeBorder(Theme.hairline))
            SheetDone(onClose: onClose)
        }
        .padding(24)
        .frame(width: Self.size.width, height: height)
        .background(Theme.background)
    }
}

/// One person: the first letters, the name, the line; a click opens the person's page.
private struct PersonRow: View {
    let name: String
    let what: String
    let url: URL?
    var isAuthor = false

    private static let circle: CGFloat = 30

    var body: some View {
        if let url {
            Link(destination: url) { face }
                .buttonStyle(.plain)
                .accessibilityHint("Opens the page on GitHub")
        } else {
            face
        }
    }

    private var face: some View {
        HStack(alignment: .top, spacing: 10) {
            Text(verbatim: Self.initials(of: name))
                .font(.caption.weight(.semibold))
                .foregroundStyle(isAuthor ? Theme.background : Color.primary)
                .frame(width: Self.circle, height: Self.circle)
                .background(isAuthor ? Theme.accent : Theme.chipFill, in: Circle())
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: name).font(.callout.weight(.semibold)).foregroundStyle(Color.primary)
                if !what.isEmpty {
                    Text(verbatim: what).font(.callout).foregroundStyle(.secondary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 4)
            if url != nil {
                Image(systemName: "arrow.up.right").font(.caption).foregroundStyle(.tertiary)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 7)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    private static func initials(of name: String) -> String {
        let words = name.split { !$0.isLetter && !$0.isNumber }
        guard let first = words.first else { return "?" }
        let letters = words.count > 1 ? "\(first.prefix(1))\(words[1].prefix(1))" : String(first.prefix(2))
        return letters.uppercased()
    }
}

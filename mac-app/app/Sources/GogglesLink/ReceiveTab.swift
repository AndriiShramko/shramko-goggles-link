import GogglesLinkCore
import SwiftUI

/// The second tab: the picture out of the goggles. Research, and what people with a Mac can do for it.
/// Nothing here starts anything.
struct ReceiveTab: View {
    /// The first tab's stream runs on.
    let isSending: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.spacing) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Goggles to Mac").font(Theme.headline)
                Text("""
                    Nothing in this app receives video from the goggles yet. Here you see where the work stands: \
                    no promise, no date. The first tab sends your Mac to the goggles as always.
                    """)
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if isSending {
                    Label("Your picture keeps running in the goggles.", systemImage: "checkmark.circle.fill")
                        .font(.callout).foregroundStyle(.green)
                }
            }
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle(text: "What is known")
                Fact(text: "Goggles 3 can share DJI's live view over USB: H.264, 1080p, about 30 frames per second.")
                Fact(text: """
                    On Windows the goggles then look like a network adapter. As far as we know macOS has no driver \
                    for that, so the Mac needs its own way in.
                    """)
                Fact(text: "The drone's own stream, with more frames and more detail, is still being studied.")
            }
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle(text: "What we need from Mac people")
                TaskCard(symbol: "eye", title: "See what your Mac sees",
                         detail: "10 minutes, no code. Your Goggles 3 and your Mac.", link: .whatYourMacSees)
                TaskCard(symbol: "record.circle", title: "Record the goggles' picture",
                         detail: "For a programmer, or for you and a strong coding agent.", link: .recorder)
                TaskCard(symbol: "play.rectangle", title: "Build the player",
                         detail: "A player and a recorder in Swift. You can start without goggles.", link: .player)
            }
            HStack(spacing: 8) {
                ChipLink(symbol: "map", text: "Read the plan", link: .receivePlan)
                ChipLink(symbol: "sparkles", text: "Prompt for your AI agent", link: .receivePrompt)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One task: what it is, for whom, and the way to it.
private struct TaskCard: View {
    let symbol: String
    let title: LocalizedStringKey
    let detail: LocalizedStringKey
    let link: ProjectLink

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: symbol).font(.title3).foregroundStyle(Theme.accent).frame(width: 26)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.callout.weight(.semibold))
                Text(detail).font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 8)
            ChipLink(symbol: "arrow.up.right", text: "Open the task", link: link)
        }
        .panel()
        .accessibilityElement(children: .combine)
    }
}

struct SectionTitle: View {
    let text: LocalizedStringKey

    var body: some View {
        Text(text).font(.headline).accessibilityAddTraits(.isHeader)
    }
}

/// One point of a list.
struct Fact: View {
    let text: LocalizedStringKey

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(verbatim: "•").foregroundStyle(.secondary).accessibilityHidden(true)
            Text(text).font(.callout).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// A chip that opens a page of the project.
struct ChipLink: View {
    let symbol: String
    let text: LocalizedStringKey
    let link: ProjectLink

    var body: some View {
        Link(destination: link.url) {
            ChipFace(symbol: symbol) {
                Text(text)
            }
        }
        .buttonStyle(.plain)
        .accessibilityHint("Opens the page on GitHub")
    }
}

/// The face of a chip that is as wide as what it holds.
struct ChipFace<Content: View>: View {
    let symbol: String
    @ViewBuilder let content: Content

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: symbol).foregroundStyle(.secondary).accessibilityHidden(true)
            content
        }
        .font(.callout)
        .foregroundStyle(Color.primary)
        .lineLimit(1)
        .fixedSize()
        .padding(.horizontal, 10)
        .frame(height: 30)
        .background(Theme.chipFill, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
        .contentShape(Rectangle())
    }
}

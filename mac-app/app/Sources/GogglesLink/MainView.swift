import GogglesLinkCore
import SwiftUI

struct MainView: View {
    let model: AppModel
    /// The tab: only what the window shows. A running stream does not know about it.
    @State private var direction: Direction
    @State private var showsUninstallConfirmation = false

    init(model: AppModel, direction: Direction = .toGoggles) {
        self.model = model
        _direction = State(initialValue: direction)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.spacing) {
            DirectionTabs(selection: $direction)
            switch direction {
            case .toGoggles: sendTab
            case .fromGoggles: ReceiveTab(isSending: model.snapshot.isRunning)
            }
            CommunityBar(model: model)
            AppFooter()
        }
        .padding(Theme.margin)
        .frame(width: Theme.windowWidth)
        .background(Theme.background.ignoresSafeArea())
        .task(id: model.hasAcceptedTerms) { model.askForScreenRecordingIfNeeded() }
        // One sheet for both: after the notes are accepted its content changes to the tutorial.
        .sheet(isPresented: .constant(!model.hasAcceptedTerms || model.showsConnectGuide)) {
            if model.hasAcceptedTerms {
                ConnectGuideView(isConnected: model.isGogglesConnected, onClose: model.closeConnectGuide)
            } else {
                ConsentView(onAccept: model.acceptTerms)
            }
        }
        .confirmationDialog("Remove receiver from the goggles?", isPresented: $showsUninstallConfirmation) {
            Button("Remove", role: .destructive, action: model.uninstallReceiver)
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("""
                Deletes the files Shramko Goggles Link copied (/vendor/natartos) from the goggles. \
                The goggles must be connected and switched on. Afterwards, switch the goggles \
                off and on to leave service mode.
                """)
        }
    }

    @ViewBuilder private var sendTab: some View {
        HStack(alignment: .top, spacing: 8) {
            StatusHeader(model: model)
            moreMenu.disabled(model.snapshot.isRunning)
        }
        if !model.toolchain.isComplete {
            SystemCheckCard(model: model)
        }
        if model.needsScreenRecordingPermission {
            ScreenRecordingCard(model: model)
        }
        if model.isChosenWindowAway {
            WindowAwayCard()
        }
        if case .failed(let problem) = model.snapshot.phase {
            ProblemCard(problem: problem)
        }
        if model.snapshot.isStreaming, let stats = model.snapshot.stats {
            StatsRow(stats: stats, picture: model.snapshot.picture)
                .transition(.opacity.combined(with: .move(edge: .top)))
        }
        composer
        LogSection(lines: model.snapshot.log)
    }

    /// The one card of the window: the picture, and under it the choices and the start button.
    private var composer: some View {
        VStack(alignment: .leading, spacing: 12) {
            GogglesPreview(model: model)
            HStack(spacing: 8) {
                SettingChips(model: model)
                    .disabled(model.snapshot.isRunning)
                Spacer(minLength: 0)
                actionButton.layoutPriority(1)
            }
        }
        .panel(padding: Theme.cardPadding)
    }

    @ViewBuilder private var actionButton: some View {
        if model.snapshot.isRunning {
            Button(action: model.stop) {
                Label("Stop", systemImage: "stop.fill")
            }
            .buttonStyle(ActionButtonStyle(fill: Theme.ink))
            .disabled(!model.snapshot.canStop)
            .keyboardShortcut(".", modifiers: .command)
        } else {
            Button(action: model.startStream) {
                Label("Connect", systemImage: "arrow.up")
            }
            .buttonStyle(ActionButtonStyle(fill: Theme.ink))
            .disabled(!model.canStart)
            .keyboardShortcut(.defaultAction)
        }
    }

    private var moreMenu: some View {
        Menu {
            Button("How to connect the goggles…", action: model.openConnectGuide)
            Divider()
            Button("Remove receiver from the goggles…") { showsUninstallConfirmation = true }
                .disabled(!model.toolchain.isComplete)
            Divider()
            Button(model.peopleTitle) { model.open(.people) }
            Button("Analog FPV in your goggles") { model.open(.analog) }
            Link("Help on GitHub", destination: ProjectLink.macTasks.url)
            if let url = Theme.supportURL {
                Divider()
                Link("Support the project…", destination: url)
            }
        } label: {
            ChipLabel(symbol: "ellipsis", showsChevron: false)
        }
        .menuStyle(.button)
        .buttonStyle(.plain)
        .menuIndicator(.hidden)
        .fixedSize()
        .focusEffectDisabled()
        .accessibilityLabel("More actions")
    }
}

private struct StatsRow: View {
    let stats: StreamStats
    let picture: PictureInfo?

    var body: some View {
        HStack(spacing: 8) {
            metric(String(localized: "In the goggles"), String(format: "%.0f", stats.shownFPS), unit: "fps")
            metric(String(localized: "Sent"), String(format: "%.0f", stats.sendFPS), unit: "fps")
            metric(String(localized: "Latency (median)"), String(format: "%.0f", stats.latencyP50ms), unit: "ms")
            metric(String(localized: "Latency (p95)"), String(format: "%.0f", stats.latencyP95ms), unit: "ms")
            if let picture {
                metric("Encoder", picture.encoder == "h264_videotoolbox" ? "Apple" : "x264", unit: nil)
            }
        }
    }

    private func metric(_ name: String, _ value: String, unit: String?) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value)
                    .font(.system(.title2, design: .rounded).monospacedDigit().weight(.semibold))
                    .contentTransition(.numericText())
                    .animation(.snappy, value: value)
                if let unit {
                    Text(unit).font(.caption).foregroundStyle(.secondary)
                }
            }
            Text(name).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
        }
        .panel()
        .accessibilityElement(children: .combine)
    }
}

private struct LogSection: View {
    let lines: [LogLine]
    @State private var isExpanded = false

    private static let height: CGFloat = 180

    var body: some View {
        DisclosureGroup(isExpanded: $isExpanded) {
            VStack(alignment: .trailing, spacing: 6) {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 1) {
                            ForEach(lines) { line in
                                Text(line.text)
                                    .font(.system(.caption, design: .monospaced))
                                    .foregroundStyle(line.level == .warn ? Color.orange : Color.primary)
                                    .textSelection(.enabled)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .id(line.id)
                            }
                        }
                        .padding(6)
                    }
                    .frame(height: Self.height)
                    .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .onChange(of: lines.last?.id) { _, last in
                        if let last { proxy.scrollTo(last, anchor: .bottom) }
                    }
                }
                Button("Copy log") {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(lines.map(\.text).joined(separator: "\n"), forType: .string)
                }
                .controlSize(.small)
                .disabled(lines.isEmpty)
            }
            .padding(.top, 6)
        } label: {
            Label("Log", systemImage: "text.alignleft").foregroundStyle(.secondary)
        }
    }
}

/// Version, origin and licence: the notice the AGPL asks an app to show.
private struct AppFooter: View {
    private static let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String

    private var title: String {
        let name = String(localized: "Shramko Goggles Link")
        return Self.version.map { "\(name) \($0)" } ?? name
    }

    var body: some View {
        HStack(spacing: 4) {
            if let url = Theme.upstreamURL {
                Link(title, destination: url)
            }
            Text(verbatim: "·")
            if let url = Theme.authorURL {
                Link("Mac app by swissgenfpv", destination: url)
            }
            Text("· AGPL-3.0, no warranty")
        }
        .font(.caption2)
        .foregroundStyle(.tertiary)
        .lineLimit(1)
        .minimumScaleFactor(0.7)
        .frame(maxWidth: .infinity)
    }
}

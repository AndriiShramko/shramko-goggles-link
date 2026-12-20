import GogglesLinkCore
import SwiftUI

/// The second tab: the picture out of the goggles, received natively.
/// The USB/RNDIS transport feeds the H.264 receive library; VideoToolbox plays it
/// and AVFoundation records it, independently and simultaneously. The send tab is unaffected.
struct ReceiveTab: View {
    let isSending: Bool
    let djiDeviceOnUSB: Bool
    @Bindable var model: ReceiveSessionModel

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.spacing) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Goggles to Mac").font(Theme.headline)
                Text("""
                    Receive the goggles' live view over USB: play it on this Mac and record it to \
                    MP4 or MOV, without re-encoding. Select the goggles and start; the rate is read \
                    from the stream automatically (override it only if your source differs).
                    """)
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if isSending {
                    Label("Your picture keeps running in the goggles.", systemImage: "checkmark.circle.fill")
                        .font(.callout).foregroundStyle(.green)
                }
            }

            deviceSection
            rateSection
            recordSection
            controls
            if model.isRunning || model.snapshot.picturesDecoded > 0 {
                ReceiveVideoView(layer: model.displaySink.layer)
                    .frame(height: 300)
                    .background(Color.black, in: RoundedRectangle(cornerRadius: 8))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                statsSection
            }
            if let error = model.lastError {
                Label(error, systemImage: "exclamationmark.triangle.fill")
                    .font(.callout).foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle(text: "Good to know")
                Fact(text: "Goggles 3 share DJI's live view over USB: H.264, 1080p, about 30 frames per second.")
                Fact(text: "Enqueued pictures are not a promise of display: the counts below separate decoded, enqueued and written.")
                Fact(text: "A recording that loses pictures keeps only its verified contiguous prefix, named \u{201C}incomplete\u{201D}, never the requested name.")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .task { model.discoverDevices() }
    }

    private var deviceSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionTitle(text: "Goggles")
            HStack(spacing: 8) {
                Image(systemName: djiDeviceOnUSB ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(djiDeviceOnUSB ? .green : .secondary)
                Text(djiDeviceOnUSB ? "A DJI device is on USB." : "No DJI device detected on USB.")
                    .font(.callout)
                Spacer()
                Button("Refresh") { model.discoverDevices() }
                    .disabled(model.isDiscovering)
            }
            if model.candidates.isEmpty {
                Text("Plug in the goggles, set OTG Wired Connection with LiveView sharing, then refresh.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Picker("Device", selection: $model.selectedDeviceID) {
                    if model.selectedDeviceID == nil {
                        Text("Choose goggles…").tag(String?.none)
                    }
                    ForEach(model.candidates) { candidate in
                        Text(candidate.place).tag(Optional(candidate.id))
                    }
                }
                .pickerStyle(.menu)
                .disabled(model.isRunning)
                if model.needsDeviceChoice {
                    Text("More than one DJI device is connected. Choose the goggles to receive from; nothing is opened until you do.")
                        .font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .panel()
    }

    private var rateSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionTitle(text: "Rate")
            Picker("Timing", selection: $model.rateMode) {
                Text("Automatic (from stream)").tag(ReceiveSessionModel.RateMode.automatic)
                Text("Nominal live-view (30 fps)").tag(ReceiveSessionModel.RateMode.nominal)
                Text("Custom rate").tag(ReceiveSessionModel.RateMode.override)
            }
            .pickerStyle(.menu)
            .disabled(model.isRunning)
            if model.rateMode == .override {
                TextField("Exact rate (30, 29.97, 30000/1001)", text: $model.rateText)
                    .textFieldStyle(.roundedBorder)
                    .disabled(model.isRunning)
            }
            if let rate = model.snapshot.rate, let source = model.snapshot.rateSource {
                Text("Resolved \(rate.numerator)/\(rate.denominator) fps (\(source.rawValue)).")
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            Text("Automatic reads the stream's own SPS/VUI timing (exact when fixed_frame_rate_flag=1, source-declared nominal otherwise); it never assumes a fixed rate. If the stream carries no usable timing, the run stops and asks for a custom rate. Arrival and picture cadence are shown only as diagnostics, never used as the source clock.")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .panel()
    }

    private var recordSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionTitle(text: "Recording")
            Toggle("Record to a file", isOn: $model.recordEnabled)
                .disabled(model.isRunning)
            if model.recordEnabled {
                TextField("Path (.mp4 or .mov)", text: $model.recordPath)
                    .textFieldStyle(.roundedBorder)
                    .disabled(model.isRunning)
            }
            switch model.recordingOutcome {
            case .published(let path):
                Label("Saved \(path)", systemImage: "checkmark.circle.fill").font(.caption).foregroundStyle(.green)
            case .publishedIncomplete(let path, let reason):
                Label("Incomplete prefix: \(path) (\(reason))", systemImage: "exclamationmark.circle")
                    .font(.caption).foregroundStyle(.orange)
            case .failed(let reason, _):
                Label("Recording failed: \(reason)", systemImage: "xmark.circle").font(.caption).foregroundStyle(.red)
            case .none where model.snapshot.recordingVerificationPending:
                Label("Recording stopped; verifying it against the transport's loss reports before saving",
                      systemImage: "clock").font(.caption).foregroundStyle(.secondary)
            case .cancelled, .none:
                EmptyView()
            }
        }
        .panel()
    }

    private var controls: some View {
        HStack(spacing: 8) {
            if model.isRunning {
                Button("Stop") { model.stop() }
                    .keyboardShortcut(.defaultAction)
                Button("Cancel") { model.cancel() }
                    .keyboardShortcut(.cancelAction)
                    .help("Discard the recording and stop without saving")
                if model.recordEnabled && model.snapshot.recordingActive {
                    Button("Stop recording") { model.stopRecording() }
                }
            } else {
                Button("Start") { model.start() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!model.canStart)
            }
            Spacer()
            if model.isRunning {
                ProgressView().controlSize(.small)
                Text(model.snapshot.state.rawValue).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private var statsSection: some View {
        let snap = model.snapshot
        return VStack(alignment: .leading, spacing: 4) {
            Text("Received \(snap.samplesDelivered) · decoded \(snap.picturesDecoded) · enqueued \(snap.picturesEnqueued) · written \(snap.picturesWritten)")
                .font(.caption.monospaced())
            Text("Presentation unknown \(snap.presentationUnknown) · shed \(snap.picturesShed) · parameter-set changes \(snap.parameterSetChangePictures)")
                .font(.caption.monospaced()).foregroundStyle(.secondary)
            if let elapsed = snap.acquisitionElapsed {
                Text(String(format: "Acquired video after %.2f s", elapsed))
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            if let transport = snap.transportState {
                Text("Transport: \(transport) · media: \(snap.state.rawValue)\(snap.videoAcquired ? "" : " (waiting for video)")")
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            if snap.bridgeUnits > 0 || snap.bridgeProtocolDropped > 0 || snap.transferDropped > 0 {
                Text("Loss stages — reassembly \(snap.bridgeProtocolDropped) · writer-queue \(snap.bridgeDropped) · transfer \(snap.transferDropped) · framing resyncs \(snap.bridgeFramingResyncs)")
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            if let arrival = snap.arrival.meanArrivalRate {
                Text(String(format: "Arrival ≈ %.1f units/s (diagnostic, not presentation)", arrival))
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            if let pictureRate = snap.cadence.meanPictureRate {
                Text(String(format: "Picture cadence ≈ %.1f pics/s (diagnostic)", pictureRate))
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
        }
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

// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The receiver-batch sync accounting, extracted from the gl-player command
// so the command and the integrated pipeline share one implementation and it can be unit
// tested on its own. The
// behaviour is the command's, unchanged: a receiver batch can contain a loss and
// its recovery, or a recovery followed by a new loss, and the sync window is measured
// against the receiver's cumulative withheld count with the right baseline per wait.
import CoreMedia
import Foundation
import GogglesLinkPlayback

/// Drives one `StreamPlayer` through receiver batches, keeping the join/loss/recovery sync
/// window correct. One driver is used from one serial context (the reader/pipeline thread),
/// matching the player's and the receiver's one-thread-at-a-time contracts.
public final class PlaybackBatchDriver: @unchecked Sendable {
    private let player: StreamPlayer
    private let rate: VideoRate
    /// When true (the integrated pipeline), initial acquisition is a "waiting for
    /// video" phase: the recovery sync window is NOT applied before the first validated
    /// IDR (`syncEstablished`). The pipeline bounds the wait with its own monotonic
    /// acquisition deadline. When false (the standalone gl-player command), the
    /// join-window behaviour is unchanged.
    private let managesAcquisition: Bool
    private var acquired: Bool
    /// The stream starts out waiting for its first validated IDR: the join window runs from here.
    private var waitingForSync = true
    private var waitBaseline = 0
    private var lastWithheld = 0
    private var lastDeliveredPictureID: Int?

    /// The withheld count to use as a wait baseline when acquisition was established inside
    /// this batch: the batch-end count minus the pictures the receiver withheld *after* the
    /// last delivered picture. Every picture with an id above the last delivered one was
    /// excluded (a delivered picture can only resume at a validated IDR), so that run belongs
    /// to the wait that has just begun, not to the baseline. Picture ids are never renumbered,
    /// so `picturesSeen - 1` is the last id the session observed.
    ///
    /// Assumption, stated because the arithmetic depends on it: in the integrated pipeline a
    /// picture above the last delivered id is excluded as *withheld* (pre-sync), never as
    /// unsupported or beyond a duration cut — the pipeline passes no duration limit, and an
    /// unsupported picture latches a failure through its own counters. This helper is only used
    /// with `managesAcquisition` (the pipeline), where that holds.
    private func withheldAtAcquisition(_ outcomes: ReceiveOutcomes) -> Int {
        guard let last = lastDeliveredPictureID else { return outcomes.withheldPictures }
        let withheldAfterLastDelivered = max(0, (outcomes.picturesSeen - 1) - last)
        return max(0, outcomes.withheldPictures - withheldAfterLastDelivered)
    }

    public init(player: StreamPlayer, rate: VideoRate, managesAcquisition: Bool = false) {
        self.player = player
        self.rate = rate
        self.managesAcquisition = managesAcquisition
        self.acquired = !managesAcquisition
    }

    /// Opens the join window before the first batch (the command does this once at start).
    /// In acquisition-managing mode this is a no-op: acquisition is handled in handleBatch
    /// and bounded by the pipeline, not by the recovery window.
    public func beginJoin() {
        if managesAcquisition { return }
        _ = player.noteSyncRequired(reason: "joining the stream", heldPictures: 0, rate: rate)
    }

    /// Accounts for one receiver batch and plays its samples. `outcomes` is the receiver's
    /// snapshot after the feed that produced `samples` (it does not change while playing).
    /// `play` ingests one sample and paces it; it returns false once the run cannot continue
    /// (the player refused, the sync window failed, or the caller was cancelled). Returns
    /// false when the run must stop. A loss and its recovery in one batch, and a recovery
    /// followed by a new loss before the batch ends, are both handled.
    public func handleBatch(_ samples: [ReceiveSample], outcomes: ReceiveOutcomes,
                            play: (ReceiveSample) -> Bool) -> Bool {
        // Initial acquisition (pipeline only): play whatever the receiver delivers
        // (nothing until the first validated IDR) WITHOUT applying the recovery sync
        // window. Once the origin is established, fall through to the recovery
        // accounting for the rest of the run.
        if managesAcquisition && !acquired {
            for sample in samples {
                let accepted = play(sample)
                lastDeliveredPictureID = sample.pictureID
                guard accepted else { return false }
            }
            guard outcomes.syncEstablished else { return true }
            acquired = true
            waitingForSync = false
            // The baseline for any wait that begins now is the withheld count *at the origin*,
            // not the batch-end count. A batch can carry the acquisition IDR and a later loss:
            // taking the batch-end count as the baseline would absorb that whole withheld run
            // (the pictures between the last delivered picture and the end of the batch) into
            // the baseline, so the recovery window could never advance for the run and a
            // long-GOP loss would only surface at EOF as "still waiting for a validated IDR"
            // instead of as the window expiry. Which of the two happened depended on
            // how the read happened to be chunked (an intermittent failure).
            lastWithheld = withheldAtAcquisition(outcomes)
            guard outcomes.isWaitingForSync else { return true }
            // A wait began inside this same batch: open it at that baseline and advance it by
            // the withheld run in this batch, exactly as the path does for a wait that
            // began in an earlier batch. The window policy itself is unchanged.
            waitBaseline = lastWithheld
            guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                          heldPictures: waitBaseline, rate: rate) else { return false }
            guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                          heldPictures: outcomes.withheldPictures, rate: rate) else { return false }
            waitingForSync = true
            lastWithheld = outcomes.withheldPictures
            return true
        }
        var recoveredInBatch = 0
        if !waitingForSync {
            var previous = lastDeliveredPictureID
            for sample in samples {
                if let previous, sample.pictureID > previous + 1, sample.isSync {
                    recoveredInBatch += sample.pictureID - previous - 1
                }
                previous = sample.pictureID
            }
        }
        var recoveryCumulative: Int?
        if waitingForSync, let first = samples.first, first.isSync {
            let cumulative: Int
            if !outcomes.isWaitingForSync {
                // The batch ended active: A's cumulative count is exactly the recovery point.
                cumulative = outcomes.withheldPictures
            } else {
                // Recovery followed by a new loss in one batch: the hole before the
                // first validated IDR is the withheld run of the wait that just ended.
                let gap: Int
                if let previous = lastDeliveredPictureID {
                    gap = max(0, first.pictureID - previous - 1)
                } else {
                    gap = max(0, first.pictureID)
                }
                cumulative = waitBaseline + gap
            }
            recoveryCumulative = cumulative
            if cumulative > waitBaseline {
                guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                              heldPictures: cumulative, rate: rate) else { return false }
            }
        }
        for sample in samples {
            let accepted = play(sample)
            lastDeliveredPictureID = sample.pictureID
            guard accepted else { return false }
        }
        if outcomes.isWaitingForSync {
            if waitingForSync {
                if let recoveryCumulative {
                    // The previous wait resolved here; a new wait began after it.
                    waitBaseline = recoveryCumulative
                    guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                                  heldPictures: waitBaseline, rate: rate) else { return false }
                    guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                                  heldPictures: outcomes.withheldPictures, rate: rate) else { return false }
                } else {
                    guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                                  heldPictures: outcomes.withheldPictures, rate: rate) else { return false }
                }
            } else {
                let baseline = min(outcomes.withheldPictures, lastWithheld + recoveredInBatch)
                waitBaseline = baseline
                guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                              heldPictures: baseline, rate: rate) else { return false }
                guard player.noteSyncRequired(reason: "waiting for a validated IDR",
                                              heldPictures: outcomes.withheldPictures, rate: rate) else { return false }
            }
        }
        waitingForSync = outcomes.isWaitingForSync
        lastWithheld = outcomes.withheldPictures
        return true
    }
}
# Playback and decoder recovery

The receive library delivers validated compressed samples (Annex-B parsing, explicit rate, exact
duration limit, output withheld across known losses). This part adds the **playback half**
as its own target, `GogglesLinkPlayer`, on the receive library's public API. The receive library's
behaviour is unchanged, and it still links neither VideoToolbox nor
AVFoundation, so a recorder can depend on it without a decoder.

- `Decoder.swift`: `H264SampleDecoder`, one VideoToolbox session, one validated sample per
  call, a bounded wait per call, explicit recovery.
- `Player.swift`: `StreamPlayer`, decode in, bounded display queue out, pictures scheduled
  on a separate monotonic host clock.
- `PlaybackRun.swift`: `SerializedReceiveSession` (one lock around every `ReceiveSession`
  call), `ChunkReader` (file or pipe, bounded poll, cancellable) and the exit gates.
- `Sources/gl-player/main.swift`: the `gl-player play` command.

```bash
swift run -j 1 gl-player play stream.h264 --fps 30000/1001 --max-seconds 0.2 [--window]
cat stream.h264 | swift run -j 1 gl-player play - --fps 30    # a pipe; --help lists the rest
```

`--fps` is required and is an exact rational (the library's `VideoRate`); there is no default
rate, as in the library. `--max-seconds` is the library's exact whole-slot limit. Hardware decode
is required by default:
a refused hardware session is an explicit skip, and the run ends at once, unless
`--software-fallback` is given. There is no invented fallback.

## Recovery model

- **Validated IDR only.** A sample's `isSync` is the only thing that opens a session; no other
  picture is submitted while sync is missing.
- **Degraded is a state, not a count.** A refused sample, a callback failure, a missed
  callback or an unconvertible image buffer drops the session, moves the generation on and
  sets `state = .awaitingValidatedIDR(reason:)`; `degradations` stays a diagnostic.
- **A known loss is not a fault.** While the receiver withholds pictures (`syncRequired`, or no
  IDR yet), playback flushes the decoder and display once and waits, without a decoder degradation. A
  loss and its recovery IDR in the same read batch are still recognised by the hole the receiver
  leaves in `pictureID`: the old generation is flushed before the IDR opens the new session, and the
  withheld run still counts against the sync window.
- **Required-window failure is separate.** If no validated IDR arrives within the sync window
  (10 s of stream by default; the picture bound is the same 10 s at the highest accepted rate),
  measured against decoder waits and against the receiver's withheld pictures alike, the player
  takes `.failed(reason:)`, the run stops reading and fails as a sync-window failure. An IDR that
  ends a wait is never counted against its own window.
- **Generation ownership.** Every callback and queued frame carries its generation; a late
  callback from an abandoned call or older session, and a frame queued before a flush, are
  discarded, never re-attributed.
- **Acceleration is queried.** The path that produced the session, what the session itself
  reports for `UsingHardwareAcceleratedVideoDecoder`, and the status of that read and of the
  real-time set are kept apart and reported.

## Exit contract

Exit 0 means the stream played to a healthy end. Recovery in the middle (a refused sample, a
missed callback, a known loss) is counted and is not a failure. Exit 1 reports each of these
under its own reason: an unreadable input or a feed error; nothing delivered; nothing decoded;
an unavailable decoder; a stream that ended with the receiver's synchronization unresolved; a
stream that ended while the decoder was **still waiting for a validated IDR** after earlier pictures
had decoded (its tail was never shown); an expired sync window. Exit 2 is a usage error.
Ctrl-C ends the run and is not a failure; an interrupt that arrives after a failure was already
latched does not hide that failure.

## Accounting and bounds

`submits`, `callbacks`, `nilCallbacks` (finished, no picture), `framesDelivered` (converted),
`picturesEnqueued`, `picturesRefused`, `picturesShed`, `picturesDiscardedStale` and
`presentationUnknown` stay separate. **Enqueue is not presentation**: the layer confirms
nothing per picture, so every enqueued picture is also counted presentation-unknown and no
counter is called "presented". Every decoded picture is enqueued, refused, shed, discarded or
still queued; the tests assert that identity.

The display queue is bounded by pictures, bytes and age and sheds its **oldest** picture first,
so a stalled layer cannot grow memory or show stale frames. Decoding is never skipped for
display backpressure: skipping one would break its successors.

## Concurrency and cancellation

`ReceiveSession` is documented one-thread-at-a-time, so `SerializedReceiveSession` serializes
`feed`/`finish`/`abort`/`outcomes` and counts only samples a call actually *returned*: when
`feed` throws, the samples it built stay the session's diagnostic `outcomes.samplesEmitted` and
were never delivered. Decode runs on the reader thread. `StreamPlayer.stats` and `H264SampleDecoder.stop`
never wait for a decode in flight: `stop` wakes the call, which tears its own session down and
owns the single generation advance; a late callback from it is discarded and counted. A finish
for an older generation never closes a newer open call. The display sink is touched only on
the display scheduler (the main queue); the AV sink asserts that, and a flush scheduled before
stop is not replayed after stop. Pipes are read with a short bounded wait, so a cancel returns
promptly, and the reader closes its descriptor exactly once. The wait is `select(2)`, not
`poll(2)`: on macOS `poll` (and kqueue) never report the end of a named FIFO whose writer has
closed, so `gl-player play - < fifo` would never finish. A descriptor above `FD_SETSIZE` falls
back to `poll`. The command paces pictures at the
stream's own rate.

## Limits

- No hardware, no goggles, no visual claim: an enqueued picture is not a shown picture, and a
  layer that has failed recovers only at the next flush (the next decoder generation).
- A picture held back by a layer that was not ready is retried when the next one arrives (and
  once more, bounded, at a natural end), not on a layer callback.
- A refused hardware session and a real missed callback are exercised with a scripted session in
  tests; this machine class has hardware H.264 decode.
- **Holes in `pictureID` are read as losses.** The receiver numbers every access unit, including
  those it rejects as unsupported (B, SP/SI, field, unsupported profile), and does not require sync for
  them. `StreamPlayer` cannot tell such a hole from a lost reference, so a hole just before a
  validated IDR flushes the decoder session and the display queue (a few queued pictures are
  dropped and the session is recreated at that IDR) and counts toward the sync window. This is
  deliberately conservative, bounded, and does not change the exit status unless the hole alone
  exceeds the window. Streams inside the library's I/P progressive boundary have no such hole.
- The same-batch window count is skipped while the decoder is already awaiting a validated IDR
  for its own reasons, so a receiver loss that recovers in the same batch as a decoder-side
  degradation is not counted against the window (it only makes the window more lenient).
- While the run is already waiting, a read batch that holds more than one recovery (an IDR, a
  new loss, a second IDR, a new loss) counts the earlier resolved runs toward the final wait,
  because `gl-player` takes the first recovery's hole as that wait's baseline. It can only
  over-count, by at most the pictures in one 64 KiB read, and needs a stream whose pictures
  are a few bytes each to reach the default window. The accounting lives in `gl-player`'s batch
  handler, which has no unit test; the cases are exercised by derived streams in the offline run.
- If `stop` runs while another thread is inside `ingest`, a picture decoded in that instant can be
  counted as discarded at stop without being counted as decoded. `gl-player` stops only after its
  reader has finished, so the command cannot reach this.
- `gl-player` paces with the wall clock; a clock step during a run perturbs its pacing only.
  Display scheduling uses the monotonic host clock.

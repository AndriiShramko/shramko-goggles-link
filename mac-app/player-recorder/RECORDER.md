# Native H.264 recording

`gl-record` copies the supported progressive H.264 samples from the receive
library into one MP4 or MOV. It reads a local Annex-B file or stdin and uses
the declared stream rate. The writer uses compressed passthrough.

```bash
gl-record record <stream.h264 | -> --out out.mp4 --fps 30 [--max-seconds 600] [--overwrite]
```

| Exit | Result |
|---|---|
| 0 | A complete, structurally verified selection at the requested path. |
| 2 | A verified contiguous prefix after a detected loss or read failure, saved as `stem.incomplete-ID.ext`. |
| 1 | An argument, recording, verification, cancellation or publication failure. If a finished file is retained, the error reports its path. |

The duration limit selects whole frame slots. `--fps` is required and has no
default: state the source rate explicitly, for example `--fps 30` or
`--fps 30000/1001`. A missing or invalid rate fails before the input is
opened and before any recording output is created.

This requirement applies to the standalone command. When the recorder is
integrated with a live stream or native app, reassess timing from reliable
stream metadata, measured timing where supported, and per-frame presentation
timestamps when available. Keep a manual override and distinguish the nominal
rate from actual presentation timing. Resolve the timing source before passing
timed samples to the recording engine.

## Input streams

The input is a local Annex-B file or stdin. Both anonymous pipes and named
FIFOs (`mkfifo`) are supported, as the input path or as stdin redirected from
one. The recorder waits interruptibly for a delayed producer, consumes the
whole stream, and treats the producer's close as the end of the stream: the
parser tail is flushed, the recording is finalised, verified and published,
and the summary's accounting closes.

macOS named-pipe semantics deserve one note. When a FIFO's last writer
closes, `poll(2)` and `kqueue(2)` report no readiness change at all, and the
end of the stream is visible only to `read(2)` itself. The same zero read
also occurs while no producer has opened the FIFO yet, so the command ends
the stream at a zero read only after the FIFO has been observed with a
writer connected (bytes read, or an idle connected writer); before that a
zero read keeps waiting, interruptibly, as a delayed input. Regular files
and anonymous pipes end at a zero read unconditionally. One consequence of
this policy: a FIFO producer that opens and closes without ever writing a
byte, within a single 100 ms polling window and unobserved by any read, is
indistinguishable from a producer that has not connected yet — the recorder
keeps waiting for a real producer and stays cancellable instead of
finalising an empty recording.

SIGINT and SIGTERM while waiting are the same deliberate interruption as
mid-recording: exit 1, nothing published, and no staging file left behind —
with one bounded exception: the cleanup join waits at most 2 s for the writer
queue, and against an append still wedged at that bound the hidden partial is
removed only when the append returns. A process that exits before then leaves
it, like any abrupt death.

## Recording and verification

`StreamRecorder` serializes access to its receive session, including EOF,
abort and outcome snapshots. Accounting begins with the actual arrays the
session returns. The command reads at most 64 KiB at a time. Library callers
should also supply bounded chunks and complete each run with `finish` or
`abort`.

The first accepted picture starts the writer. A single serial writer queue
drains compressed samples within the count and byte limits, including the
sample currently being appended. Refusals retry with a bounded wait. The
writer uses exact rate-derived media and movie timescales.

The count bound caps *queued* work, not what one `feed` may carry. A chunk
that yields more pictures than the bound is offered in runs that fit and the
caller waits (bounded by `maxBackpressureWait`, never a busy spin) for the
writer to make room in between, so one oversized batch can no longer be
mistaken for writer backpressure. The wait budget is per batch: one `feed`
gets one `maxBackpressureWait` for its whole batch. A writer that makes no
room within the batch's budget latches the loss through the normal overflow
bucket — and so does a single feed whose batch cannot drain inside one
budget, even against a writer that keeps making room; the same bytes in
bounded chunks (for example `gl-record`'s 64 KiB reads) do complete. Both
sides are pinned by `WriterTests`, and this is
why library callers should supply bounded chunks. The byte bound stays a hard
limit (a single sample larger than it can never be waited for).

A known loss closes the selection at the last provable continuous prefix.
A picture-ID hole blocks all later pictures. If the parser reports a loss
without identifying its location inside a batch, that entire batch is
withheld. EOF is flushed through the same checks, including when the first
eligible picture is still buffered. The recorder reconciles every offer and
accepted sample before publication.

An AVAssetReader compressed walk checks the H.264 track, the exact number of
samples, presentation times, durations, sync flags and end position. A
streaming digest checks the compressed bytes and sample boundaries in order.
Zero-sample, zero-byte markers are excluded from the media counts. The reader
must reach its completed state. Codec continuity and structural validation
cannot detect missing source pictures that leave no observable gap or other
loss signal.

## Destination and interruption

The writer stages beside the destination in a hidden, unique
`.<name>.gl-player-partial-<UUID>.<mp4|mov>` file. The container extension is
required for AVFoundation read-back. Use a local filesystem and a directory
where other processes cannot replace the staging file or move its parent
while recording.

Create-only publication links an eligible staging file atomically. Explicit
`--overwrite` permits a clean recording to rename over the destination
entry. Incomplete clips always use create-only publication under their own
name. The CLI checks input aliases by device and inode, including stdin
redirected from a file. A verification failure labels the retained staging
file unvalidated. A post-commit directory flush or staging-unlink failure is
reported separately from the successful publication.

SIGINT and SIGTERM observed before publication cancel the run and clean the
staging file as soon as the writer queue is free; the cleanup join is bounded
(2 s), and an append still wedged at the bound is abandoned with a warning —
the staging file is then removed when that append returns. An abrupt process
death (or an exit before the abandoned cleanup ran) can leave a hidden partial
file. Later runs leave it alone and use their own staging path. There is no
automatic salvage after an abrupt termination.

## Tests

Use `swift test -j 1` with Xcode from this package. The recorder tests read the
same tracked synthetic vectors as the receiver tests. Missing or unreadable
fixtures fail the run. To exercise the EXDEV case, set
`GL_RECORD_TEST_EXDEV_DIR` to an owned writable directory on a different
filesystem from the testing temp directory.

Two location assumptions, both fail-closed when they no longer hold. The
record tests resolve their fixtures relative to their compiled source-file
path, so the package must still be where it was when it was built: a moved or
renamed source tree makes fixture reads fail visibly (they never skip). The
CLI tests drive the built `gl-record` from beside the XCTest bundle, which is
where SwiftPM puts it, including with `--scratch-path` and in either build
configuration; a missing product fails the tests with the resolved path. The
harness's own controls (missing product, oversized diagnostics, deadline with
SIGTERM and SIGKILL escalation, child reaping) are ordinary tests in
`HarnessTests` and run with the suite. `GL_FIXTURE_DIR` is not used by this
package.

The recorder uses the same receive library as native playback and registers
a separate library, command and test target.

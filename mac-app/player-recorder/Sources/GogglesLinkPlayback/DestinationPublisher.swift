// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Destination publication for the recorder (issue #264, r7): the finished staging
// file becomes the user's destination in ONE atomic system call, so there is no
// moment in which the destination is checked and then acted on, and no moment in
// which an existing destination is absent.
//
//   createOnly  link(2) — creates the destination name only if nothing holds it.
//               A file, a live or dangling symlink, or a directory that exists or
//               appears concurrently is refused with EEXIST and left untouched.
//               A filesystem that cannot hard-link refuses loudly (EPERM, ENOTSUP,
//               EMLINK, ENOSYS); there is deliberately no check-then-move fallback.
//   overwrite   rename(2) — atomically replaces whatever entry holds the name: a
//               symlink is replaced *as a link* (its target is never followed or
//               touched), a directory is refused (EISDIR/ENOTEMPTY) and never
//               removed, and the destination is the old entry or the whole new
//               file — never absent.
//
// This is the same primitive pair `scripts/acceptance_run.sh` publishes with, so
// the CLI recorder and the acceptance script refuse and replace identically.
//
// What is claimed, and what is not:
//
//   Atomic visibility — the single link(2) or rename(2) call. An observer sees the
//   destination name absent or held by its previous entry (create-only: exactly one
//   publisher wins; overwrite: the old entry or the whole new file, never absent),
//   never a half-written file. This is the only guarantee this type makes.
//
//   Best-effort crash durability — the staged file is fsync(2)'d before publication
//   and the destination directory after it, to make it more likely that the data and
//   the new directory entry have reached the drive when a crash or power loss
//   happens. It is not a guarantee: fsync(2) hands the data to the drive, which may
//   still hold it in its own cache or write it out of order, and F_FULLFSYNC is
//   deliberately not used. After a crash the destination may be missing or may hold
//   less than the whole recording; nothing here promises otherwise. The one crash
//   statement relied on is rename(2)'s own: an instance of the new name exists even
//   if the system crashes in the middle of the operation.
//
//   After publication — once link(2)/rename(2) has succeeded, a failed removal of
//   the staging name or a failed directory flush is reported as a warning in
//   `Publication.warnings`; publication is never reported as failed afterwards.
//
//   Staging ownership — `staging` must be an application-owned path (the recorder's
//   hidden sibling `.<name>.gl-player-partial-<UUID>`) that nobody else can replace
//   while `publish` runs, in a directory the application controls. lstat, open and
//   link are separate path-based calls, and on Darwin link(2) follows a symbolic
//   link given as its source. This type protects the DESTINATION name; it does not
//   defend against a party that can rewrite the staging path or its parent
//   directories. Such a party shares the destination's directory and could change
//   the destination directly, so no additional privilege boundary is involved.
//
// Measured offline on macOS 27 (APFS), 2026-12-13: link(2) returns EEXIST(17) for
// every existing destination type; rename(2) returns EISDIR(21) for a directory
// destination; renameatx_np(RENAME_EXCL) behaves identically to link(2) there, but
// its behaviour on filesystems without the exclusive-rename capability is not
// documented, so link(2) is the selected primitive.
import Foundation
import Darwin

public enum DestinationPublisher {

    /// What the caller is authorised to do to an existing destination entry.
    public enum Mode: Sendable {
        /// Publish only if the destination does not exist. Never replaces anything.
        case createOnly
        /// Atomically replace an existing eligible entry (explicitly authorised).
        case overwrite
    }

    /// Why publication did not happen. Every case carries enough to tell the user
    /// exactly what stood in the way and where.
    public enum PublicationError: Error, Equatable, Sendable {
        /// There is no staged file at publication time (it never existed or was
        /// removed concurrently).
        case stagingMissing(String)
        /// The staged path exists but is not a regular file (a symlink, directory,
        /// fifo, ...): publishing it would not publish a recording.
        case stagingNotRegular(String)
        /// createOnly: an entry (file, symlink — live or dangling — or directory)
        /// exists at the destination, or appeared while publishing. Nothing was
        /// touched.
        case destinationExists(String)
        /// overwrite: the destination is, or became, a directory. Directories are
        /// never replaced or removed by publication.
        case destinationIsDirectory(String)
        /// Staging and destination are on different filesystems; the atomic move is
        /// impossible. The destination was not touched.
        case crossDevice(String)
        /// The filesystem cannot perform the required atomic operation (e.g. no
        /// hard links for createOnly). No non-atomic fallback is attempted.
        case unsupported(String)
        /// Any other operating-system failure, with the call, path and strerror.
        case failed(String)
    }

    /// A successful publication, with non-fatal notes (cleanup or directory-flush
    /// steps that failed after the destination already held the recording).
    public struct Publication: Equatable, Sendable {
        public init(warnings: [String] = []) { self.warnings = warnings }
        public var warnings: [String]
    }

    /// Publishes `staging` to `destination` in one atomic step for `mode`.
    ///
    /// `staging` must be an application-owned path that no other party can replace
    /// while this runs (see the header: this protects the destination name, not the
    /// staging path or its parent directories).
    ///
    /// On success (createOnly) the staging name is removed — the destination holds
    /// the only name for the data; (overwrite) the staging file *is* the move. On
    /// failure nothing is removed anywhere: the caller keeps or discards its own
    /// staging file, and the destination (including a symlink and its target) is
    /// exactly as it was.
    public static func publish(staging: URL, to destination: URL, mode: Mode) throws -> Publication {
        let stagingPath = staging.path
        let destinationPath = destination.path
        var warnings: [String] = []

        // The staged recording must be an existing regular file *right now*. This
        // validates the path at the time of the call; it does not protect it
        // afterwards. lstat, never stat, so that a symlink or a directory given as
        // staging is refused instead of followed or treated as a recording. A
        // symlink swapped in after this check is not caught: on Darwin link(2)
        // follows a symlink given as its source and would link the target's file,
        // not the symlink (see "Staging ownership" in the header), which is why
        // `staging` must be a path nobody else can replace.
        var info = stat()
        guard lstat(stagingPath, &info) == 0 else {
            if errno == ENOENT { throw PublicationError.stagingMissing(stagingPath) }
            throw PublicationError.failed("lstat(\(stagingPath)): \(errnoText())")
        }
        guard (info.st_mode & S_IFMT) == S_IFREG else {
            throw PublicationError.stagingNotRegular("\(stagingPath) (\(kindName(info.st_mode)))")
        }

        // Best-effort crash durability, first half: the recording's bytes are handed
        // to the drive while only its private staging name exists. A failure here aborts before
        // anything is published — a file that cannot be flushed must not become the
        // user's destination.
        try fsyncFile(at: stagingPath)

        switch mode {
        case .createOnly:
            // One call, no check before it: link(2) either creates the destination
            // name or fails with EEXIST for whatever already holds it. A concurrent
            // creator loses nothing and wins nothing — exactly one publisher can
            // succeed for a given destination name.
            errno = 0
            if link(stagingPath, destinationPath) != 0 {
                switch errno {
                case EEXIST:
                    throw PublicationError.destinationExists(destinationPath)
                case EXDEV:
                    throw PublicationError.crossDevice(
                        "link(2) \(stagingPath) -> \(destinationPath): \(errnoText(EXDEV))")
                case EPERM, ENOTSUP, EMLINK, ENOSYS:
                    // ENOTSUP and EOPNOTSUPP are the same value on Darwin.
                    throw PublicationError.unsupported(
                        "link(2) \(destinationPath): \(errnoText()) — this filesystem cannot publish create-only; no non-atomic fallback is attempted")
                default:
                    throw PublicationError.failed("link(2) \(destinationPath): \(errnoText())")
                }
            }
            // The destination now holds the wanted name; staging is only a second
            // name for the same data. A failed unlink leaves a harmless extra name —
            // it can never turn a completed publication into a reported failure.
            errno = 0
            if unlink(stagingPath) != 0 {
                warnings.append(
                    "published, but the staging file could not be removed: \(stagingPath): \(errnoText())")
            }
        case .overwrite:
            // One call: rename(2) swaps the entry atomically. It never follows a
            // symlink at the destination (the link is replaced as a link), never
            // removes a directory (EISDIR/ENOTEMPTY — measured EISDIR(21) on
            // macOS/APFS for both empty and non-empty directories), and never has
            // the destination absent between old and new.
            errno = 0
            if rename(stagingPath, destinationPath) != 0 {
                switch errno {
                case EISDIR, ENOTEMPTY:
                    throw PublicationError.destinationIsDirectory(destinationPath)
                case EXDEV:
                    throw PublicationError.crossDevice(
                        "rename(2) \(stagingPath) -> \(destinationPath): \(errnoText(EXDEV))")
                default:
                    throw PublicationError.failed("rename(2) \(destinationPath): \(errnoText())")
                }
            }
        }

        // Best-effort crash durability, second half: the new directory entry is
        // handed to the drive (fsync, not F_FULLFSYNC: no power-loss guarantee). The publication has already succeeded — a flush failure is a
        // warning, never a failure (reporting failure for a published file would
        // misstate what happened).
        syncDirectory(of: destinationPath, warnings: &warnings)
        return Publication(warnings: warnings)
    }

    // MARK: diagnostics and durability helpers

    private static func errnoText(_ code: Int32 = errno) -> String {
        let text = strerror(code).map { String(cString: $0) } ?? "unknown error"
        return "\(text) (errno \(code))"
    }

    private static func kindName(_ mode: mode_t) -> String {
        switch mode & S_IFMT {
        case S_IFDIR: return "directory"
        case S_IFLNK: return "symbolic link"
        case S_IFIFO: return "fifo"
        case S_IFSOCK: return "socket"
        case S_IFBLK: return "block device"
        case S_IFCHR: return "character device"
        default: return "non-regular file"
        }
    }

    private static func fsyncFile(at path: String) throws {
        // O_RDONLY: fsync(2) flushes the file's data regardless of the open mode,
        // and read-only keeps this step able to fail only for real reasons.
        let fd = open(path, O_RDONLY)
        guard fd >= 0 else {
            throw PublicationError.failed("open(\(path)) for fsync: \(errnoText())")
        }
        defer { close(fd) }
        if fsync(fd) != 0 {
            throw PublicationError.failed("fsync(\(path)): \(errnoText())")
        }
    }

    private static func syncDirectory(of path: String, warnings: inout [String]) {
        let directory = URL(fileURLWithPath: path).deletingLastPathComponent().path
        let fd = open(directory, O_RDONLY)
        guard fd >= 0 else {
            warnings.append(
                "the destination directory could not be opened to flush it: \(directory): \(errnoText())")
            return
        }
        defer { close(fd) }
        if fsync(fd) != 0 {
            warnings.append(
                "the destination directory could not be flushed: \(directory): \(errnoText())")
        }
    }
}

extension DestinationPublisher.PublicationError: CustomStringConvertible {
    public var description: String {
        switch self {
        case .stagingMissing(let path):
            return "the staged recording is missing: \(path)"
        case .stagingNotRegular(let path):
            return "the staged file is not a regular file: \(path)"
        case .destinationExists(let path):
            return "an entry already exists at the destination: \(path)"
        case .destinationIsDirectory(let path):
            return "the destination is a directory — never replaced or removed: \(path)"
        case .crossDevice(let message), .unsupported(let message), .failed(let message):
            return message
        }
    }
}

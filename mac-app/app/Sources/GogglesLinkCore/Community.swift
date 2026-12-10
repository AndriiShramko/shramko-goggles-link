import Foundation

/// The people who built the project: `gui/ui/community/snapshot.json` of this repository (in the app:
/// Resources/community.json) and the published feed, cleaned by the same rules as `gui/community.py`:
/// plain text only, capped lengths, https links to GitHub (and the few hosts the Windows program knows).
public struct Community: Equatable, Sendable {
    public struct Author: Equatable, Sendable {
        public let name: String
        public let about: String
        public let url: URL
    }

    public struct Person: Equatable, Sendable {
        public let login: String
        public let name: String
        /// The person's page; nil when the data has no link we open.
        public let url: URL?
        /// What the person made possible, one line; empty when the data says nothing.
        public let what: String
    }

    /// The day the data was made ("2026-12-09"), or empty.
    public let generated: String
    public let author: Author
    /// Alphabetical by name.
    public let people: [Person]

    public static let maxBytes = 256 * 1024
    private static let maxPeople = 1_000
    private static let maxLatest = 20
    private static let nameCap = 80
    private static let textCap = 160
    private static let linkCap = 300
    private static let contributionKinds = ["code", "goggles_test", "translation", "bug_report", "review", "idea", "help"]
    private static let reviewHosts: Set<String> = [
        "dev.to", "facebook.com", "flyreelstudio.eu", "habr.com", "instagram.com", "linkedin.com", "medium.com",
        "news.ycombinator.com", "reddit.com", "tiktok.com", "vimeo.com", "x.com", "youtu.be", "youtube.com",
    ]

    /// The cleaned data, or nil when it is not this kind of data at all.
    public static func parse(_ data: Data) -> Community? {
        guard data.count <= maxBytes,
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              wholeNumber(object["schema"]) == 1,
              let rows = object["people"] as? [Any]
        else { return nil }
        let hosts = (object["review_hosts"] as? [Any] ?? []).compactMap { $0 as? String }
            .map { $0.lowercased() }.filter(reviewHosts.contains)
        let people = rows.prefix(maxPeople).compactMap { person($0, hosts) }.sorted {
            ($0.name.lowercased(), $0.login.lowercased()) < ($1.name.lowercased(), $1.login.lowercased())
        }
        return Community(generated: day(object["generated"]), author: author(object["author"]), people: people)
    }

    /// The list without the author of the Mac app: the sheet names the author first, above everybody.
    public var peopleBesideMacAuthor: [Person] {
        people.filter { $0.login.lowercased() != MacAppAuthor.login }
    }

    /// This data or `other`, whichever is newer: the list in the window is never older than the app's own.
    public func orNewer(_ other: Community?) -> Community {
        guard let other, !other.people.isEmpty, other.generated >= generated else { return self }
        return other
    }

    // MARK: - Cleaning

    private static func author(_ value: Any?) -> Author {
        let row = value as? [String: Any] ?? [:]
        let name = cleanText(row["name"], cap: nameCap)
        let about = cleanText(row["about"], cap: textCap)
        return Author(name: name.isEmpty ? "Andrii Shramko" : name,
                      about: about.isEmpty ? "Author of Shramko Goggles Link and ShramkoGSFPV" : about,
                      url: cleanLink(row["url"]) ?? ProjectLink.author.url)
    }

    private static func person(_ value: Any, _ hosts: [String]) -> Person? {
        guard let row = value as? [String: Any], contributions(row["kinds"]) > 0 else { return nil }
        let login = cleanLogin(row["login"])
        let name = cleanText(row["name"], cap: nameCap)
        guard !(login.isEmpty && name.isEmpty) else { return nil }
        let what = cleanText(row["what"], cap: textCap)
        let page = login.isEmpty ? nil : URL(string: "https://github.com/\(login)")
        return Person(login: login, name: name.isEmpty ? login : name,
                      url: cleanLink(row["url"], hosts: hosts) ?? page,
                      what: what.isEmpty ? newest(row["latest"]) : what)
    }

    private static func contributions(_ value: Any?) -> Int {
        let kinds = value as? [String: Any] ?? [:]
        return contributionKinds.reduce(0) { $0 + min(max(wholeNumber(kinds[$1]) ?? 0, 0), 100_000) }
    }

    /// The line of the newest contribution; the data may come without a line of the person's own.
    private static func newest(_ value: Any?) -> String {
        let entries = (value as? [Any] ?? []).prefix(maxLatest).compactMap { entry -> (day: String, what: String)? in
            guard let row = entry as? [String: Any], let kind = row["kind"] as? String,
                  contributionKinds.contains(kind) else { return nil }
            let found = (day: day(row["date"]), what: cleanText(row["what"], cap: textCap))
            return found.day.isEmpty || found.what.isEmpty ? nil : found
        }
        return entries.reduce((day: "", what: "")) { $1.day > $0.day ? $1 : $0 }.what
    }

    /// One line of plain text: no control, zero-width or direction characters, and no longer than `cap`.
    static func cleanText(_ value: Any?, cap: Int) -> String {
        guard let text = value as? String else { return "" }
        let blank: Unicode.Scalar = " "
        var visible = String.UnicodeScalarView()
        for scalar in text.unicodeScalars {
            visible.append(isHidden(scalar) ? blank : scalar)
        }
        let line = String(visible).split(whereSeparator: \.isWhitespace).joined(separator: " ")
        guard line.unicodeScalars.count > cap else { return line }
        return String(line.unicodeScalars.prefix(cap - 1)).trimmingCharacters(in: .whitespaces) + "…"
    }

    private static func isHidden(_ scalar: Unicode.Scalar) -> Bool {
        switch scalar.value {
        case 0x00...0x1F, 0x7F...0x9F, 0x200B...0x200F, 0x202A...0x202E, 0x2066...0x2069, 0xFEFF: return true
        default: return false
        }
    }

    static func cleanLogin(_ value: Any?) -> String {
        guard let text = value as? String, (1...39).contains(text.utf8.count), let first = text.utf8.first,
              isLetterOrDigit(first), text.utf8.allSatisfy({ isLetterOrDigit($0) || $0 == UInt8(ascii: "-") })
        else { return "" }
        return text
    }

    /// `value` when it is an https address on github.com or one of `hosts`, with no user, port or odd
    /// characters in it; else nil.
    static func cleanLink(_ value: Any?, hosts: [String] = []) -> URL? {
        let scheme = "https://"
        guard let text = value as? String, (1...linkCap).contains(text.utf8.count),
              text.utf8.allSatisfy({ $0 > 0x20 && $0 < 0x7F && $0 != UInt8(ascii: "\\") }),
              text.lowercased().hasPrefix(scheme) else { return nil }
        let host = text.dropFirst(scheme.count).prefix { !"/?#".contains($0) }.lowercased()
        guard host.utf8.allSatisfy({ isLetterOrDigit($0) || $0 == UInt8(ascii: ".") || $0 == UInt8(ascii: "-") }),
              host == "github.com" || hosts.contains(where: { host == $0 || host.hasSuffix("." + $0) }),
              let url = URL(string: text), url.host()?.lowercased() == host else { return nil }
        return url
    }

    /// "2026-12-09", or empty.
    private static func day(_ value: Any?) -> String {
        guard let text = value as? String else { return "" }
        let parts = text.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.map(\.utf8.count) == [4, 2, 2],
              text.utf8.allSatisfy({ (0x30...0x39).contains($0) || $0 == UInt8(ascii: "-") }),
              let month = Int(parts[1]), let date = Int(parts[2]),
              (1...12).contains(month), (1...31).contains(date) else { return "" }
        return text
    }

    private static func isLetterOrDigit(_ byte: UInt8) -> Bool {
        switch byte {
        case 0x30...0x39, 0x41...0x5A, 0x61...0x7A: return true
        default: return false
        }
    }

    /// JSON's true and false are numbers too for Foundation; not here.
    private static func wholeNumber(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
        return Int(exactly: number)
    }
}

/// Who made the Mac app. Fixed here, so that the name is in the window even when the list is not.
public enum MacAppAuthor {
    public static let name = "swissgenfpv"
    /// The personal account on GitHub (in lower case); "swissgenfpv" there is the organization that holds the app.
    public static let login = "tinob-lgtm"
}

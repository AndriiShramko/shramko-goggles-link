import Foundation

/// The published list of people. Asked only when the list is opened; it is the app's only use of the network.
public enum CommunityFeed {
    public typealias Get = @Sendable (URL) async throws -> Data

    /// In this order (COMMUNITY_FEED_URLS in gui/jsapi.py).
    public static let addresses = [
        "https://raw.githubusercontent.com/AndriiShramko/shramko-goggles-link/update-feed/community.json",
        "https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-goggles-link@update-feed/community.json",
    ]
    private static let timeout: TimeInterval = 3

    /// The first good answer, or nil: whatever is odd (no network, too slow, too large, not our data) is
    /// silently nothing, and the list inside the app stays.
    public static func load() async -> Community? {
        await load(get: { try await download($0) })
    }

    static func load(get: Get) async -> Community? {
        for address in addresses.compactMap({ URL(string: $0) }) {
            if let data = try? await get(address), let community = Community.parse(data) {
                return community
            }
        }
        return nil
    }

    private static func download(_ address: URL) async throws -> Data {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = timeout
        configuration.timeoutIntervalForResource = timeout
        configuration.httpShouldSetCookies = false
        configuration.httpAdditionalHeaders = ["User-Agent": "ShramkoGogglesLink", "Accept": "application/json"]
        let session = URLSession(configuration: configuration, delegate: HTTPSOnly(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        let (bytes, response) = try await session.bytes(from: address)
        guard let answer = response as? HTTPURLResponse, answer.statusCode == 200,
              answer.expectedContentLength <= Int64(Community.maxBytes) else { throw URLError(.badServerResponse) }
        var data = Data()
        for try await byte in bytes {
            data.append(byte)
            guard data.count <= Community.maxBytes else { throw URLError(.dataLengthExceedsMaximum) }
        }
        return data
    }
}

private final class HTTPSOnly: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? {
        request.url?.scheme?.lowercased() == "https" ? request : nil
    }
}

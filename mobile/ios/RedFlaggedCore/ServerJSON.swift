import Foundation

/// A finished (or unfinished) check, as the server reported it.
public struct CheckResult: Equatable, Sendable {
    public let done: Bool
    public let verdict: Verdict
    /// The ready-made answer in the person's language (headline, reasons, advice).
    public let reply: String?
    public let videoURL: URL?

    public init(done: Bool, verdict: Verdict, reply: String?, videoURL: URL?) {
        self.done = done
        self.verdict = verdict
        self.reply = reply
        self.videoURL = videoURL
    }

    public static let unfinished = CheckResult(done: false, verdict: .notSure, reply: nil, videoURL: nil)
}

public struct Submitted: Equatable, Sendable {
    public let jobId: String
    public let done: Bool
}

public enum APIError: Error, Equatable {
    case badResponse
    case insecureServer
    case tooBig
    case http(Int, String?)
}

/// Parses the server's JSON. Anything unexpected becomes "not sure", never a clean result.
public enum ServerJSON {
    private static func object(_ data: Data) throws -> [String: Any] {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw APIError.badResponse
        }
        return object
    }

    public static func apiKey(_ data: Data) throws -> String {
        guard let key = try object(data)["api_key"] as? String, !key.isEmpty else { throw APIError.badResponse }
        return key
    }

    public static func submitted(_ data: Data) throws -> Submitted {
        let json = try object(data)
        guard let jobId = json["job_id"] as? String, !jobId.isEmpty else { throw APIError.badResponse }
        return Submitted(jobId: jobId, done: (json["status"] as? String) == "DONE")
    }

    /// `server` resolves relative media links (the local server gives "/local/blobs/…").
    public static func result(_ data: Data, server: URL? = nil) throws -> CheckResult {
        let json = try object(data)
        guard (json["status"] as? String) == "DONE" else { return .unfinished }
        let outcome = json["outcome"] as? [String: Any]
        let verdict = Verdict(rawValue: outcome?["verdict"] as? String ?? "") ?? .notSure
        let reply = (json["reply"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        var video: URL?
        if let link = (json["media"] as? [String: Any])?["video"] as? String, !link.isEmpty {
            video = URL(string: link, relativeTo: server)?.absoluteURL
        }
        return CheckResult(done: true, verdict: verdict, reply: reply, videoURL: video)
    }

    public static func error(_ data: Data) -> String? {
        (try? object(data))?["error"] as? String
    }
}

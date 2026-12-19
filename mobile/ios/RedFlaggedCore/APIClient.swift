import Foundation

/// What a check shows the person: always some answer, never a silent failure.
public struct CheckOutcome: Equatable, Sendable {
    public let verdict: Verdict
    public let text: String
    public let videoURL: URL?

    public init(verdict: Verdict, text: String, videoURL: URL?) {
        self.verdict = verdict
        self.text = text
        self.videoURL = videoURL
    }
}

/// Talks to the Red Flagged API with a per-device key (POST /v1/devices once).
public final class APIClient {
    public typealias Sleep = (Double) async -> Void

    #if DEBUG
    public static let debugBuild = true
    #else
    public static let debugBuild = false
    #endif

    private let settings: SharedSettings
    private let session: URLSession
    private let sleep: Sleep
    private let allowHTTP: Bool

    public init(
        settings: SharedSettings,
        session: URLSession = .shared,
        allowHTTP: Bool = APIClient.debugBuild,
        sleep: @escaping Sleep = { seconds in _ = try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000)) }
    ) {
        self.settings = settings
        self.session = session
        self.allowHTTP = allowHTTP
        self.sleep = sleep
    }

    // MARK: - Checks that always return something to show

    public func check(text: String) async -> CheckOutcome {
        let lang = settings.language
        do {
            let submitted = try await submit(text: text)
            let result = await waitForResult(jobId: submitted.jobId)
            return outcome(result, lang)
        } catch {
            return CheckOutcome(verdict: .notSure, text: Wording.notSure(lang), videoURL: nil)
        }
    }

    public func check(file data: Data, fileName: String, type: ItemType, caption: String? = nil) async -> CheckOutcome {
        let lang = settings.language
        do {
            let submitted = try await submit(file: data, fileName: fileName, type: type, caption: caption)
            let result = await waitForResult(jobId: submitted.jobId)
            return outcome(result, lang)
        } catch APIError.tooBig {
            return CheckOutcome(verdict: .notSure, text: Wording.tooBig(lang), videoURL: nil)
        } catch {
            return CheckOutcome(verdict: .notSure, text: Wording.notSure(lang), videoURL: nil)
        }
    }

    private func outcome(_ result: CheckResult, _ lang: String) -> CheckOutcome {
        guard result.done, let reply = result.reply else {
            return CheckOutcome(verdict: .notSure, text: Wording.notSure(lang), videoURL: nil)
        }
        return CheckOutcome(verdict: result.verdict, text: reply, videoURL: result.videoURL)
    }

    // MARK: - API calls

    /// Signs this device up once. Nothing personal is sent.
    public func ensureDevice() async throws -> String {
        if let key = settings.apiKey { return key }
        let data = try await request("POST", "/v1/devices", body: [:], auth: false)
        let key = try ServerJSON.apiKey(data)
        settings.apiKey = key
        return key
    }

    public func submit(text: String) async throws -> Submitted {
        let clipped = String(text.prefix(Logic.maxTextCharacters))
        var body: [String: Any] = ["language": settings.language]
        switch Logic.type(forText: clipped) {
        case .link:
            body["type"] = ItemType.link.rawValue
            body["url"] = Logic.linkAddress(clipped)
        default:
            body["type"] = ItemType.text.rawValue
            body["text"] = clipped
        }
        return try ServerJSON.submitted(try await request("POST", "/v1/checks", body: body))
    }

    public func submit(file data: Data, fileName: String, type: ItemType, caption: String? = nil) async throws -> Submitted {
        guard data.count <= Logic.maxFileBytes else { throw APIError.tooBig }
        var body: [String: Any] = [
            "type": type.rawValue,
            "language": settings.language,
            "filename": fileName,
            "file_base64": data.base64EncodedString(),
        ]
        if let caption, !caption.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            body["caption"] = String(caption.prefix(1000))
        }
        return try ServerJSON.submitted(try await request("POST", "/v1/checks", body: body))
    }

    public func result(jobId: String) async throws -> CheckResult {
        let job = jobId.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? jobId
        let lang = settings.language.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? "en"
        let data = try await request("GET", "/v1/checks/\(job)?language=\(lang)", body: nil)
        return try ServerJSON.result(data, server: URL(string: settings.server))
    }

    /// Polls until the check is done or the time limit passes (then: not finished → "not sure").
    public func waitForResult(jobId: String, total: Double = 90) async -> CheckResult {
        for delay in Logic.pollDelays(total: total) {
            if let current = try? await self.result(jobId: jobId), current.done { return current }
            await self.sleep(delay)
        }
        return .unfinished
    }

    private func request(_ method: String, _ path: String, body: [String: Any]?, auth: Bool = true) async throws -> Data {
        guard let url = URL(string: settings.server + path), Logic.isAllowed(url, allowHTTP: allowHTTP) else {
            throw APIError.insecureServer
        }
        var request = URLRequest(url: url, timeoutInterval: 30)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if auth {
            request.setValue(try await ensureDevice(), forHTTPHeaderField: "X-Api-Key")
        }
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await session.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401, auth { settings.apiKey = nil } // the key was removed: sign up again next time
        guard (200..<300).contains(status) else { throw APIError.http(status, ServerJSON.error(data)) }
        return data
    }
}

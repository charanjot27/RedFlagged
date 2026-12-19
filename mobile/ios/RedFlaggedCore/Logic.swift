import Foundation

/// The kinds of item the server can check (`type` in POST /v1/checks).
public enum ItemType: String, CaseIterable, Sendable {
    case text, link, photo, video, app, tool
}

/// The server's verdict. The phone never decides it; it only shows what the server's rules said.
public enum Verdict: String, Sendable {
    case danger = "DANGER"
    case notSure = "NOT_SURE"
    case nothingBadFound = "NOTHING_BAD_FOUND"
}

/// Pure rules shared by the app, the keyboard and the share extension.
public enum Logic {
    /// Largest file we send (the server's limit).
    public static let maxFileBytes = 20 * 1024 * 1024
    /// Longest text we send.
    public static let maxTextCharacters = 8000

    /// Text that is only a web address is checked as a link; anything else as a message.
    public static func type(forText text: String) -> ItemType {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let isLink = trimmed.range(
            of: "^(https?://|www\\.)\\S+$",
            options: [.regularExpression, .caseInsensitive]
        ) != nil
        return isLink ? .link : .text
    }

    /// The address to send for a link: the server accepts only http(s) addresses.
    public static func linkAddress(_ text: String) -> String {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.lowercased().hasPrefix("www.") ? "https://" + trimmed : trimmed
    }

    /// The type for a shared file, from its name and its uniform type identifier(s).
    public static func type(forFileName name: String, typeIdentifiers: [String]) -> ItemType {
        let lower = name.lowercased()
        if lower.hasSuffix(".apk") || lower.hasSuffix(".xapk") { return .app }
        if typeIdentifiers.contains(where: { $0 == "com.android.package-archive" }) { return .app }
        if typeIdentifiers.contains(where: { $0.hasPrefix("public.image") || $0 == "public.jpeg" || $0 == "public.png" || $0 == "public.heic" }) {
            return .photo
        }
        if typeIdentifiers.contains(where: { $0.hasPrefix("public.movie") || $0 == "public.mpeg-4" || $0 == "com.apple.quicktime-movie" }) {
            return .video
        }
        let photoEndings = [".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif"]
        let videoEndings = [".mp4", ".mov", ".m4v", ".3gp", ".webm"]
        if photoEndings.contains(where: lower.hasSuffix) { return .photo }
        if videoEndings.contains(where: lower.hasSuffix) { return .video }
        return .tool
    }

    /// Waits between polls for a running check: quick at first, then slower, within `total` seconds.
    public static func pollDelays(total: Double = 90) -> [Double] {
        var delays: [Double] = []
        var spent = 0.0
        var next = 1.0
        while spent + next <= total {
            delays.append(next)
            spent += next
            next = min(next + 0.5, 4.0)
        }
        return delays
    }

    /// "http://host:8080/" -> "http://host:8080"; adds https:// when no scheme is given.
    public static func normalizedServer(_ raw: String) -> String {
        var server = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        while server.hasSuffix("/") { server.removeLast() }
        if !server.isEmpty, !server.lowercased().hasPrefix("http://"), !server.lowercased().hasPrefix("https://") {
            server = "https://" + server
        }
        return server
    }

    /// https always; plain http only when allowed (debug builds, for a server on your own network).
    public static func isAllowed(_ url: URL, allowHTTP: Bool) -> Bool {
        switch url.scheme?.lowercased() {
        case "https": return true
        case "http": return allowHTTP
        default: return false
        }
    }
}

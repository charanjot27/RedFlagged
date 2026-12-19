import Foundation

/// Settings for the app and its extensions. With a paid Apple developer account and the App Group
/// `group.app.redflagged` turned on, all three share them; without it (free accounts) each keeps its
/// own copy and the extensions use the server address built into them (RF_DEFAULT_SERVER).
/// The device key is stored here too: it only links this device to its own checks.
public final class SharedSettings {
    public static let appGroup = "group.app.redflagged"
    public static let fallbackServer = "http://127.0.0.1:8080"

    private let defaults: UserDefaults
    private let builtInServer: String

    public init(defaults: UserDefaults? = nil, bundle: Bundle = .main) {
        self.defaults = defaults ?? UserDefaults(suiteName: Self.appGroup) ?? .standard
        let fromBundle = bundle.object(forInfoDictionaryKey: "RFDefaultServer") as? String
        let usable = fromBundle.map(Logic.normalizedServer).flatMap { $0.isEmpty || $0.contains("$(") ? nil : $0 }
        builtInServer = usable ?? Self.fallbackServer
    }

    public var server: String {
        get { defaults.string(forKey: "server").map(Logic.normalizedServer) ?? builtInServer }
        set {
            let value = Logic.normalizedServer(newValue)
            if value != server { apiKey = nil } // a different server needs its own device key
            defaults.set(value, forKey: "server")
        }
    }

    public var language: String {
        get { Wording.language(defaults.string(forKey: "language") ?? Wording.deviceLanguage()) }
        set { defaults.set(Wording.language(newValue), forKey: "language") }
    }

    public var consented: Bool {
        get { defaults.bool(forKey: "consented") }
        set { defaults.set(newValue, forKey: "consented") }
    }

    public var apiKey: String? {
        get { defaults.string(forKey: "api_key") }
        set { defaults.set(newValue, forKey: "api_key") }
    }
}

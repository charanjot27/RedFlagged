import RedFlaggedCore
import SwiftUI
import UIKit

@main
struct RedFlaggedApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            ContentView().environmentObject(model)
        }
    }
}

/// App state. The verdict text always comes from the server; the app never writes its own.
@MainActor
final class AppModel: ObservableObject {
    let settings: SharedSettings
    @Published var consented: Bool
    @Published var language: String {
        didSet { settings.language = language }
    }
    @Published var server: String
    @Published var input = ""
    @Published var answer: String?
    @Published var verdict: Verdict?
    @Published var busy = false

    init(settings: SharedSettings = SharedSettings()) {
        self.settings = settings
        consented = settings.consented
        language = settings.language
        server = settings.server
    }

    func agree() {
        settings.consented = true
        consented = true
    }

    func saveServer() {
        settings.server = server
        server = settings.server
    }

    func pasteFromClipboard() {
        if let text = UIPasteboard.general.string { input = text }
    }

    func check() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !busy else { return }
        busy = true
        answer = Wording.checking(language)
        verdict = nil
        let client = APIClient(settings: settings)
        Task {
            let outcome = await client.check(text: text)
            answer = outcome.text
            verdict = outcome.verdict
            busy = false
        }
    }
}

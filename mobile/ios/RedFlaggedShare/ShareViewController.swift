import RedFlaggedCore
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// Share → Red Flagged from WhatsApp or any app: messages, links, photos, videos and files.
final class ShareViewController: UIViewController {
    private let model = ShareModel()

    override func viewDidLoad() {
        super.viewDidLoad()
        model.finish = { [weak self] in
            self?.extensionContext?.completeRequest(returningItems: nil, completionHandler: nil)
        }
        let host = UIHostingController(rootView: ShareView(model: model))
        addChild(host)
        host.view.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(host.view)
        NSLayoutConstraint.activate([
            host.view.topAnchor.constraint(equalTo: view.topAnchor),
            host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        host.didMove(toParent: self)

        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        model.start(providers: items.flatMap { $0.attachments ?? [] }, text: items.compactMap { $0.attributedContentText?.string }.first)
    }
}

/// What was shared, read from the item providers.
enum SharedContent {
    case text(String)
    case file(Data, name: String, type: ItemType)
    case tooBig
    case nothing
}

@MainActor
final class ShareModel: ObservableObject {
    @Published var answer: String
    @Published var verdict: Verdict?
    @Published var needsConsent: Bool
    @Published var busy = false
    var finish: () -> Void = {}

    let settings = SharedSettings()
    private lazy var client = APIClient(settings: settings)
    private var pending: (providers: [NSItemProvider], text: String?)?

    init() {
        answer = Wording.checking(SharedSettings().language)
        needsConsent = !SharedSettings().consented
    }

    var language: String { settings.language }

    func start(providers: [NSItemProvider], text: String?) {
        guard !needsConsent else {
            pending = (providers, text)
            answer = Wording.consent(language)
            return
        }
        run(providers: providers, text: text)
    }

    func agree() {
        settings.consented = true
        needsConsent = false
        answer = Wording.checking(language)
        if let pending { run(providers: pending.providers, text: pending.text) }
        pending = nil
    }

    private func run(providers: [NSItemProvider], text: String?) {
        busy = true
        Task {
            let content = await Self.read(providers: providers, text: text)
            let outcome: CheckOutcome
            switch content {
            case .text(let value):
                outcome = await client.check(text: value)
            case .file(let data, let name, let type):
                outcome = await client.check(file: data, fileName: name, type: type, caption: text)
            case .tooBig:
                outcome = CheckOutcome(verdict: .notSure, text: Wording.tooBig(language), videoURL: nil)
            case .nothing:
                outcome = CheckOutcome(verdict: .notSure, text: Wording.notSure(language), videoURL: nil)
            }
            answer = outcome.text
            verdict = outcome.verdict
            busy = false
        }
    }

    // MARK: - Reading what was shared

    private static func read(providers: [NSItemProvider], text: String?) async -> SharedContent {
        for provider in providers {
            let types = provider.registeredTypeIdentifiers
            if let fileType = types.first(where: { isFileType($0) }) {
                return await loadFile(provider, typeIdentifier: fileType, allTypes: types)
            }
        }
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            if let url = await loadItem(provider, UTType.url.identifier) as? URL, !url.isFileURL {
                return .text(url.absoluteString)
            }
        }
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier) {
            if let value = await loadItem(provider, UTType.plainText.identifier) as? String,
               !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                return .text(value)
            }
        }
        if let text, !text.isEmpty { return .text(text) }
        return .nothing
    }

    private static func isFileType(_ identifier: String) -> Bool {
        guard let type = UTType(identifier) else { return false }
        if type.conforms(to: .url) || type.conforms(to: .plainText) { return false }
        return type.conforms(to: .image) || type.conforms(to: .movie) || type.conforms(to: .data)
    }

    private static func loadItem(_ provider: NSItemProvider, _ typeIdentifier: String) async -> NSSecureCoding? {
        await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: typeIdentifier, options: nil) { item, _ in
                continuation.resume(returning: item)
            }
        }
    }

    private static func loadFile(_ provider: NSItemProvider, typeIdentifier: String, allTypes: [String]) async -> SharedContent {
        await withCheckedContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: typeIdentifier) { url, _ in
                // The file is removed when this handler returns, so read it now (size-checked first).
                guard let url else {
                    continuation.resume(returning: .nothing)
                    return
                }
                let size = (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
                guard size <= Logic.maxFileBytes else {
                    continuation.resume(returning: .tooBig)
                    return
                }
                guard let data = try? Data(contentsOf: url) else {
                    continuation.resume(returning: .nothing)
                    return
                }
                let name = provider.suggestedName.map { name in
                    url.pathExtension.isEmpty || name.contains(".") ? name : name + "." + url.pathExtension
                } ?? url.lastPathComponent
                let type = Logic.type(forFileName: name, typeIdentifiers: allTypes)
                continuation.resume(returning: .file(data, name: name, type: type))
            }
        }
    }
}

struct ShareView: View {
    @ObservedObject var model: ShareModel

    private var colour: Color {
        switch model.verdict {
        case .danger?: return Color(red: 0.70, green: 0.15, blue: 0.12)
        case .notSure?: return Color(red: 0.54, green: 0.35, blue: 0.0)
        case .nothingBadFound?: return Color(red: 0.12, green: 0.44, blue: 0.26)
        case nil: return .primary
        }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if model.busy { ProgressView() }
                    Text(model.answer)
                        .font(model.verdict == .danger ? .title3.bold() : .body)
                        .foregroundColor(colour)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                    if model.needsConsent {
                        Button(Wording.agree(model.language)) { model.agree() }
                            .buttonStyle(.borderedProminent)
                            .tint(Color(red: 0.78, green: 0.16, blue: 0.16))
                    }
                }
                .padding()
            }
            .navigationTitle("🚩 Red Flagged")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(Wording.done(model.language)) { model.finish() }
                }
            }
        }
    }
}

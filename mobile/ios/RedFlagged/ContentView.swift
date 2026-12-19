import RedFlaggedCore
import SwiftUI
import UIKit

struct ContentView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        NavigationStack {
            if model.consented { SetupView() } else { ConsentView() }
        }
        .tint(Color(red: 0.78, green: 0.16, blue: 0.16))
    }
}

struct ConsentView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text("app.tagline").font(.headline).foregroundColor(.secondary)
                Text("consent.title").font(.title2.bold())
                Text("consent.text")
                LanguagePicker()
                Button {
                    model.agree()
                } label: {
                    Text("consent.agree").frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
            }
            .padding()
        }
        .navigationTitle("🚩 Red Flagged")
    }
}

struct SetupView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.openURL) private var openURL

    var body: some View {
        Form {
            Section("check.title") {
                TextEditor(text: $model.input)
                    .frame(minHeight: 100)
                    .accessibilityLabel(Text("check.placeholder"))
                HStack {
                    Button("check.paste") { model.pasteFromClipboard() }
                    Spacer()
                    Button("check.button") { model.check() }
                        .buttonStyle(.borderedProminent)
                        .disabled(model.busy)
                }
                if let answer = model.answer {
                    Text(answer)
                        .font(model.verdict == .danger ? .headline : .body)
                        .foregroundColor(colour(model.verdict))
                        .textSelection(.enabled)
                }
            }

            Section("keyboard.title") {
                Text("keyboard.steps")
                Button("keyboard.open") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
            }

            Section("share.title") {
                Text("share.steps")
            }

            Section("calls.title") {
                Text("calls.text")
            }

            Section("settings.language") {
                LanguagePicker()
            }

            Section {
                TextField("http://192.168.1.20:8080", text: $model.server)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                Button("settings.save") { model.saveServer() }
            } header: {
                Text("settings.server")
            } footer: {
                Text("settings.server.help")
            }
        }
        .navigationTitle("🚩 Red Flagged")
    }

    private func colour(_ verdict: Verdict?) -> Color {
        switch verdict {
        case .danger?: return Color(red: 0.70, green: 0.15, blue: 0.12)
        case .notSure?: return Color(red: 0.54, green: 0.35, blue: 0.0)
        case .nothingBadFound?: return Color(red: 0.12, green: 0.44, blue: 0.26)
        case nil: return .primary
        }
    }
}

struct LanguagePicker: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Picker("settings.language", selection: $model.language) {
            Text("English").tag("en")
            Text("हिन्दी").tag("hi")
            Text("ਪੰਜਾਬੀ").tag("pa")
            Text("Hinglish").tag("hinglish")
        }
        .pickerStyle(.segmented)
    }
}

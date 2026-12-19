import RedFlaggedCore
import UIKit

/// A simple keyboard with a red "🚩 Check copied" bar. Copy any forward or link (or select text you
/// typed), tap the bar, and the server's answer appears above the keys. Tap the answer to expand it.
/// The keyboard sends nothing unless you tap 🚩, and it needs "Allow Full Access" for the network.
final class KeyboardViewController: UIInputViewController {
    private let settings = SharedSettings()
    private lazy var client = APIClient(settings: settings)

    private let checkButton = UIButton(type: .system)
    private let answerLabel = UILabel()
    private let answerScroll = UIScrollView()
    private let keyRows = UIStackView()
    private var answerHeight: NSLayoutConstraint?
    private var globeKeys: [UIButton] = []

    private var shifted = false
    private var symbols = false
    private var expanded = false
    private var running: Task<Void, Never>?

    private static let letterRows: [[String]] = [
        ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
        ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
        ["⇧", "z", "x", "c", "v", "b", "n", "m", "⌫"],
    ]
    private static let symbolRows: [[String]] = [
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
        ["@", "#", "₹", "&", "-", "+", "(", ")", "/"],
        ["*", "\"", "'", ":", ";", "!", "?", ",", "⌫"],
    ]

    override func viewDidLoad() {
        super.viewDidLoad()
        buildBar()
        buildKeys()
        let height = view.heightAnchor.constraint(equalToConstant: 300)
        height.priority = UILayoutPriority(999)
        height.isActive = true
    }

    override func viewWillLayoutSubviews() {
        super.viewWillLayoutSubviews()
        let showGlobe = needsInputModeSwitchKey
        globeKeys.forEach { $0.isHidden = !showGlobe }
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        if running == nil { show(Wording.hint(settings.language), bold: false) }
    }

    // MARK: - The 🚩 bar

    private func buildBar() {
        let bar = UIStackView()
        bar.axis = .horizontal
        bar.spacing = 8
        bar.alignment = .center
        bar.translatesAutoresizingMaskIntoConstraints = false

        checkButton.setTitle(Wording.checkButton(settings.language), for: .normal)
        checkButton.setTitleColor(.white, for: .normal)
        checkButton.backgroundColor = UIColor(red: 0.78, green: 0.16, blue: 0.16, alpha: 1)
        checkButton.layer.cornerRadius = 8
        checkButton.titleLabel?.font = .boldSystemFont(ofSize: 15)
        checkButton.contentEdgeInsets = UIEdgeInsets(top: 8, left: 10, bottom: 8, right: 10)
        checkButton.setContentHuggingPriority(.required, for: .horizontal)
        checkButton.addTarget(self, action: #selector(checkTapped), for: .touchUpInside)
        checkButton.accessibilityLabel = Wording.checkButton(settings.language)

        answerLabel.numberOfLines = 0
        answerLabel.font = .systemFont(ofSize: 14)
        answerLabel.translatesAutoresizingMaskIntoConstraints = false
        answerScroll.translatesAutoresizingMaskIntoConstraints = false
        answerScroll.addSubview(answerLabel)
        answerScroll.addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(answerTapped)))

        bar.addArrangedSubview(checkButton)
        bar.addArrangedSubview(answerScroll)
        view.addSubview(bar)

        let answerHeight = answerScroll.heightAnchor.constraint(equalToConstant: 48)
        self.answerHeight = answerHeight
        NSLayoutConstraint.activate([
            bar.topAnchor.constraint(equalTo: view.topAnchor, constant: 6),
            bar.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 6),
            bar.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -6),
            answerHeight,
            answerLabel.topAnchor.constraint(equalTo: answerScroll.contentLayoutGuide.topAnchor),
            answerLabel.bottomAnchor.constraint(equalTo: answerScroll.contentLayoutGuide.bottomAnchor),
            answerLabel.leadingAnchor.constraint(equalTo: answerScroll.contentLayoutGuide.leadingAnchor),
            answerLabel.trailingAnchor.constraint(equalTo: answerScroll.contentLayoutGuide.trailingAnchor),
            answerLabel.widthAnchor.constraint(equalTo: answerScroll.frameLayoutGuide.widthAnchor),
        ])

        keyRows.axis = .vertical
        keyRows.spacing = 6
        keyRows.distribution = .fillEqually
        keyRows.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(keyRows)
        NSLayoutConstraint.activate([
            keyRows.topAnchor.constraint(equalTo: bar.bottomAnchor, constant: 6),
            keyRows.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 3),
            keyRows.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -3),
            keyRows.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -4),
        ])
    }

    @objc private func checkTapped() {
        let lang = settings.language
        guard hasFullAccess else {
            show(Wording.needFullAccess(lang), bold: true)
            return
        }
        if !settings.consented {
            // The keyboard cannot show the app's consent screen, so it shows the same words once.
            show(Wording.consent(lang) + "\n\n" + Wording.agree(lang) + ": 🚩", bold: false)
            settings.consented = true
            return
        }
        let selected = textDocumentProxy.selectedText?.trimmingCharacters(in: .whitespacesAndNewlines)
        let copied = UIPasteboard.general.string?.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let text = [selected, copied].compactMap({ $0 }).first(where: { !$0.isEmpty }) else {
            show(Wording.copyFirst(lang), bold: false)
            return
        }
        show(Wording.checking(lang), bold: false)
        checkButton.isEnabled = false
        running = Task { [weak self] in
            guard let self else { return }
            let outcome = await self.client.check(text: text)
            self.show(outcome.text, bold: outcome.verdict == .danger)
            self.checkButton.isEnabled = true
            self.running = nil
        }
    }

    @objc private func answerTapped() {
        expanded.toggle()
        answerHeight?.constant = expanded ? 150 : 48
        view.setNeedsLayout()
    }

    private func show(_ text: String, bold: Bool) {
        answerLabel.text = text
        answerLabel.font = bold ? .boldSystemFont(ofSize: 14) : .systemFont(ofSize: 14)
        answerScroll.setContentOffset(.zero, animated: false)
    }

    // MARK: - Keys

    private func buildKeys() {
        keyRows.arrangedSubviews.forEach { $0.removeFromSuperview() }
        globeKeys = []
        let rows = symbols ? Self.symbolRows : Self.letterRows
        for row in rows {
            keyRows.addArrangedSubview(rowView(row.map { key(for: $0) }))
        }
        let modeKey = key(for: symbols ? "ABC" : "123")
        let globe = key(for: "🌐")
        globe.addTarget(self, action: #selector(handleInputModeList(from:with:)), for: .allTouchEvents)
        globeKeys.append(globe)
        let space = key(for: "space")
        let enter = key(for: "return")
        let bottom = rowView([modeKey, globe, space, enter])
        space.widthAnchor.constraint(equalTo: modeKey.widthAnchor, multiplier: 3).isActive = true
        keyRows.addArrangedSubview(bottom)
        globe.isHidden = !needsInputModeSwitchKey
    }

    private func rowView(_ keys: [UIButton]) -> UIStackView {
        let row = UIStackView(arrangedSubviews: keys)
        row.axis = .horizontal
        row.spacing = 5
        row.distribution = .fillProportionally
        if keys.count > 4 { row.distribution = .fillEqually }
        return row
    }

    private func key(for label: String) -> UIButton {
        let button = UIButton(type: .system)
        let title = (shifted && label.count == 1) ? label.uppercased() : label
        button.setTitle(title, for: .normal)
        button.setTitleColor(.label, for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: label.count == 1 ? 22 : 15)
        button.backgroundColor = .secondarySystemBackground
        button.layer.cornerRadius = 6
        button.accessibilityLabel = label
        if label != "🌐" {
            button.addTarget(self, action: #selector(keyTapped(_:)), for: .touchUpInside)
        }
        return button
    }

    @objc private func keyTapped(_ sender: UIButton) {
        guard let label = sender.accessibilityLabel else { return }
        switch label {
        case "⇧":
            shifted.toggle()
            buildKeys()
        case "⌫":
            textDocumentProxy.deleteBackward()
        case "123", "ABC":
            symbols.toggle()
            buildKeys()
        case "space":
            textDocumentProxy.insertText(" ")
        case "return":
            textDocumentProxy.insertText("\n")
        default:
            textDocumentProxy.insertText(shifted ? label.uppercased() : label)
            if shifted {
                shifted = false
                buildKeys()
            }
        }
    }
}

import XCTest
@testable import RedFlaggedCore

final class LogicTests: XCTestCase {
    func testTextThatIsOnlyALinkIsALink() {
        XCTAssertEqual(Logic.type(forText: "https://sbi-kyc-update.example/login"), .link)
        XCTAssertEqual(Logic.type(forText: "  www.example.com  "), .link)
        XCTAssertEqual(Logic.type(forText: "Your KYC is pending https://x.example now"), .text)
        XCTAssertEqual(Logic.type(forText: "Share the OTP"), .text)
        XCTAssertEqual(Logic.linkAddress(" www.example.com "), "https://www.example.com")
        XCTAssertEqual(Logic.linkAddress("https://a.example/x"), "https://a.example/x")
    }

    func testSharedFilesGetTheRightType() {
        XCTAssertEqual(Logic.type(forFileName: "wedding_card.pdf.apk", typeIdentifiers: []), .app)
        XCTAssertEqual(Logic.type(forFileName: "IMG_1.HEIC", typeIdentifiers: ["public.heic"]), .photo)
        XCTAssertEqual(Logic.type(forFileName: "x", typeIdentifiers: ["public.image"]), .photo)
        XCTAssertEqual(Logic.type(forFileName: "clip.mov", typeIdentifiers: []), .video)
        XCTAssertEqual(Logic.type(forFileName: "skill.zip", typeIdentifiers: ["public.zip-archive"]), .tool)
    }

    func testPollingStaysWithinTheTimeLimit() {
        let delays = Logic.pollDelays(total: 90)
        XCTAssertEqual(delays.first, 1.0)
        XCTAssertLessThanOrEqual(delays.reduce(0, +), 90)
        XCTAssertTrue(delays.allSatisfy { $0 <= 4.0 })
        XCTAssertTrue(Logic.pollDelays(total: 0.5).isEmpty)
    }

    func testServerAddressesAndHttpsRule() {
        XCTAssertEqual(Logic.normalizedServer(" http://192.168.1.20:8080/ "), "http://192.168.1.20:8080")
        XCTAssertEqual(Logic.normalizedServer("api.example.com"), "https://api.example.com")
        XCTAssertTrue(Logic.isAllowed(URL(string: "https://a.example")!, allowHTTP: false))
        XCTAssertFalse(Logic.isAllowed(URL(string: "http://a.example")!, allowHTTP: false))
        XCTAssertTrue(Logic.isAllowed(URL(string: "http://a.example")!, allowHTTP: true))
    }

    func testWordingFallsBackToEnglishAndNeverSaysSafe() {
        XCTAssertEqual(Wording.language("xx"), "en")
        XCTAssertEqual(Wording.deviceLanguage(["hi-IN"]), "hi")
        for lang in Wording.languages {
            XCTAssertFalse(Wording.notSure(lang).lowercased().contains("safe"))
            XCTAssertTrue(Wording.notSure(lang).hasPrefix("⚠️"))
        }
    }

    func testSettingsDefaultsAndNewServerForgetsTheKey() {
        let defaults = UserDefaults(suiteName: "rf-test-\(UUID().uuidString)")!
        let settings = SharedSettings(defaults: defaults)
        XCTAssertEqual(settings.server, SharedSettings.fallbackServer)
        XCTAssertFalse(settings.consented)
        settings.apiKey = "rf_old"
        settings.server = "http://192.168.1.20:8080/"
        XCTAssertEqual(settings.server, "http://192.168.1.20:8080")
        XCTAssertNil(settings.apiKey)
        settings.language = "nonsense"
        XCTAssertEqual(settings.language, "en")
    }
}

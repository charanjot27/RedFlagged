import XCTest
@testable import RedFlaggedCore

/// Answers like the Red Flagged API, inside the test (no network).
final class StubProtocol: URLProtocol {
    static var handler: ((URLRequest, Data?) -> (Int, String))?
    static var seen: [(request: URLRequest, body: Data?)] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let body = request.httpBody ?? request.httpBodyStream.map(Self.read)
        Self.seen.append((request, body))
        let (status, text) = Self.handler?(request, body) ?? (404, #"{"error":"not found"}"#)
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(text.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}

    private static func read(_ stream: InputStream) -> Data {
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            if count <= 0 { break }
            data.append(buffer, count: count)
        }
        return data
    }
}

final class APIClientTests: XCTestCase {
    private var settings: SharedSettings!
    private var client: APIClient!
    private var polls = 0

    override func setUp() {
        super.setUp()
        StubProtocol.seen = []
        polls = 0
        let defaults = UserDefaults(suiteName: "rf-test-\(UUID().uuidString)")!
        settings = SharedSettings(defaults: defaults)
        settings.server = "http://rf.test"
        settings.language = "hi"
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubProtocol.self]
        client = APIClient(settings: settings, session: URLSession(configuration: config), allowHTTP: true, sleep: { _ in })
        StubProtocol.handler = { [unowned self] request, _ in
            switch (request.httpMethod ?? "", request.url?.path ?? "") {
            case ("POST", "/v1/devices"): return (201, #"{"api_key":"rf_test","client_id":"dev_1"}"#)
            case ("POST", "/v1/checks"): return (202, #"{"job_id":"job_1","status":"RUNNING"}"#)
            case ("GET", "/v1/checks/job_1"):
                self.polls += 1
                if self.polls < 3 { return (200, #"{"job_id":"job_1","status":"RUNNING"}"#) }
                return (200, #"{"status":"DONE","outcome":{"verdict":"DANGER"},"reply":"🚩 ख़तरा।","media":{}}"#)
            default: return (404, #"{"error":"not found"}"#)
            }
        }
    }

    override func tearDown() {
        StubProtocol.handler = nil
        super.tearDown()
    }

    private func body(_ index: Int) throws -> [String: Any] {
        let data = try XCTUnwrap(StubProtocol.seen[index].body)
        return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    func testTextCheckSignsUpOnceSendsTheKeyAndPollsInTheChosenLanguage() async throws {
        let first = await client.check(text: "Share the OTP now or your account will be blocked")
        XCTAssertEqual(first.verdict, .danger)
        XCTAssertEqual(first.text, "🚩 ख़तरा।")

        polls = 0
        _ = await client.check(text: "https://sbi-kyc-update.example/login")

        let paths = StubProtocol.seen.map { $0.request.url?.path ?? "" }
        XCTAssertEqual(paths.filter { $0 == "/v1/devices" }.count, 1)
        let checks = StubProtocol.seen.enumerated().filter { $0.element.request.url?.path == "/v1/checks" }
        XCTAssertTrue(checks.allSatisfy { $0.element.request.value(forHTTPHeaderField: "X-Api-Key") == "rf_test" })
        XCTAssertEqual(try body(checks[0].offset)["type"] as? String, "text")
        XCTAssertEqual(try body(checks[1].offset)["type"] as? String, "link")
        XCTAssertEqual(try body(checks[1].offset)["url"] as? String, "https://sbi-kyc-update.example/login")
        let poll = try XCTUnwrap(StubProtocol.seen.first { $0.request.url?.path == "/v1/checks/job_1" })
        XCTAssertEqual(poll.request.url?.query, "language=hi")
    }

    func testFileCheckSendsBase64AndRejectsHugeFiles() async throws {
        let result = await client.check(file: Data([80, 75, 3, 4]), fileName: "wedding_card.pdf.apk", type: .app)
        XCTAssertEqual(result.verdict, .danger)
        let index = try XCTUnwrap(StubProtocol.seen.firstIndex { $0.request.url?.path == "/v1/checks" })
        XCTAssertEqual(try body(index)["file_base64"] as? String, "UEsDBA==")
        XCTAssertEqual(try body(index)["type"] as? String, "app")

        let huge = await client.check(file: Data(count: Logic.maxFileBytes + 1), fileName: "big.mp4", type: .video)
        XCTAssertEqual(huge.verdict, .notSure)
        XCTAssertEqual(huge.text, Wording.tooBig("hi"))
    }

    func testServerErrorsAndTimeoutsAreNotSureNeverClean() async {
        StubProtocol.handler = { _, _ in (500, #"{"error":"boom"}"#) }
        let failed = await client.check(text: "hello")
        XCTAssertEqual(failed.verdict, .notSure)
        XCTAssertEqual(failed.text, Wording.notSure("hi"))

        StubProtocol.handler = { request, _ in
            switch request.url?.path ?? "" {
            case "/v1/devices": return (201, #"{"api_key":"rf_test"}"#)
            case "/v1/checks": return (202, #"{"job_id":"job_2","status":"RUNNING"}"#)
            default: return (200, #"{"status":"RUNNING"}"#)
            }
        }
        let slow = await client.check(text: "hello")
        XCTAssertEqual(slow.verdict, .notSure)
    }

    func testPlainHttpIsRefusedInReleaseBuilds() async {
        let strict = APIClient(settings: settings, session: .shared, allowHTTP: false, sleep: { _ in })
        do {
            _ = try await strict.ensureDevice()
            XCTFail("http must be refused")
        } catch {
            XCTAssertEqual(error as? APIError, .insecureServer)
        }
    }

    func testRemovedKeyIsForgottenSoTheDeviceSignsUpAgain() async {
        settings.apiKey = "rf_old"
        StubProtocol.handler = { _, _ in (401, #"{"error":"invalid API key"}"#) }
        _ = await client.check(text: "hello")
        XCTAssertNil(settings.apiKey)
    }
}

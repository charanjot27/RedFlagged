import XCTest
@testable import RedFlaggedCore

final class ServerJSONTests: XCTestCase {
    private func data(_ s: String) -> Data { Data(s.utf8) }

    func testRunningCheckIsNotDone() throws {
        let result = try ServerJSON.result(data(#"{"job_id":"job_1","status":"RUNNING","outcome":null}"#))
        XCTAssertFalse(result.done)
        XCTAssertNil(result.reply)
    }

    func testDoneCheckGivesTheAnswerAndResolvesTheVideoLink() throws {
        let body = #"{"status":"DONE","outcome":{"verdict":"DANGER"},"reply":"🚩 DANGER.","media":{"video":"/local/blobs/evidence/j.mp4?sig=1"}}"#
        let result = try ServerJSON.result(data(body), server: URL(string: "http://192.168.1.20:8080"))
        XCTAssertTrue(result.done)
        XCTAssertEqual(result.verdict, .danger)
        XCTAssertEqual(result.reply, "🚩 DANGER.")
        XCTAssertEqual(result.videoURL?.absoluteString, "http://192.168.1.20:8080/local/blobs/evidence/j.mp4?sig=1")
    }

    func testMissingVerdictIsNotSureNeverClean() throws {
        let result = try ServerJSON.result(data(#"{"status":"DONE","outcome":{}}"#))
        XCTAssertEqual(result.verdict, .notSure)
    }

    func testSubmittedKeysAndErrors() throws {
        XCTAssertEqual(try ServerJSON.submitted(data(#"{"job_id":"job_9","status":"DONE"}"#)), Submitted(jobId: "job_9", done: true))
        XCTAssertEqual(try ServerJSON.apiKey(data(#"{"api_key":"rf_abc"}"#)), "rf_abc")
        XCTAssertEqual(ServerJSON.error(data(#"{"error":"rate limit reached"}"#)), "rate limit reached")
        XCTAssertThrowsError(try ServerJSON.submitted(data("not json")))
    }
}

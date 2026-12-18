package app.redflagged

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ApiJsonTest {
    @Test
    fun runningCheckIsNotDone() {
        val result = ApiJson.result("""{"job_id":"job_1","status":"RUNNING","outcome":null}""")
        assertFalse(result.done)
        assertNull(result.reply)
    }

    @Test
    fun doneCheckGivesTheServersAnswerAndVideo() {
        val body = """{"status":"DONE","outcome":{"verdict":"DANGER"},
            "reply":"🚩 DANGER. Do not open this.","media":{"video":"https://x.example/v.mp4"}}"""
        val result = ApiJson.result(body)
        assertTrue(result.done)
        assertEquals("DANGER", result.verdict)
        assertEquals("🚩 DANGER. Do not open this.", result.reply)
        assertEquals("https://x.example/v.mp4", result.videoUrl)
    }

    @Test
    fun missingVerdictIsNotSureNeverClean() {
        val result = ApiJson.result("""{"status":"DONE","outcome":{}}""")
        assertEquals("NOT_SURE", result.verdict)
    }

    @Test
    fun submittedAndCallerAndErrors() {
        assertEquals(ApiJson.Submitted("job_9", true), ApiJson.submitted("""{"job_id":"job_9","status":"DONE"}"""))
        assertEquals(ApiJson.Caller(4, 3), ApiJson.caller("""{"status":"REPORTED","reports":4,"warn_at":3}"""))
        assertEquals("rate limit reached", ApiJson.error("""{"error":"rate limit reached"}"""))
        assertNull(ApiJson.error("not json"))
        assertEquals("rf_abc", ApiJson.apiKey("""{"api_key":"rf_abc","client_id":"dev_1"}"""))
    }
}

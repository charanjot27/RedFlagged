package app.redflagged

import android.app.Application
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Runs the app's API client against a real Red Flagged server, to prove both sides agree.
 * Skipped unless RF_SERVER is set, e.g.:
 *   redflagged serve --port 8080 &  RF_SERVER=http://127.0.0.1:8080 ./gradlew testDebugUnitTest
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class RealServerContractTest {
    private val server = System.getProperty("rf.server").orEmpty()

    @Test
    fun appAndServerAgree() {
        assumeTrue("set RF_SERVER to run", server.isNotEmpty())
        val app: Application = ApplicationProvider.getApplicationContext()
        val prefs = Prefs(app).apply {
            consented = true
            this.server = this@RealServerContractTest.server
            apiKey = null
            language = "en"
        }
        val api = Api(prefs)

        val submitted = api.submitText("URGENT: your SBI account is blocked. Share the OTP you received now.")
        val result = api.waitForResult(submitted.jobId, totalMs = 30_000)
        assertTrue(result.done)
        assertNotNull(result.reply)
        assertTrue(result.reply!!.startsWith("⚠️") || result.reply!!.startsWith("🚩"))
        assertTrue(!result.reply!!.lowercase().contains("safe"))

        val number = "919000000001"
        assertEquals(0, api.caller(number).reports)
        api.reportCaller(number)
        api.reportCaller(number) // the same device counts once
        assertEquals(1, api.caller(number).reports)

        // "Add Red Flagged to the call": a ticket when the server has a join number, else a clear 503.
        val ticket = try {
            api.protectCall()
        } catch (e: Api.ApiException) {
            assertEquals(503, e.status)
            return
        }
        assertEquals(6, ticket.code.length)
        assertTrue(ticket.dial.startsWith("tel:" + ticket.joinNumber + ",,"))
        val warnings = api.callWarnings(ticket.sessionId, ticket.watchToken, 0)
        assertEquals("WAITING", warnings.status)
        assertTrue(warnings.warnings.isEmpty())
    }
}

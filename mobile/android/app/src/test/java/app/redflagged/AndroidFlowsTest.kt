package app.redflagged

import android.app.Application
import android.app.NotificationManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.net.Uri
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream

/** The app's real screens, keyboard and call alerts, run against a fake Red Flagged server. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AndroidFlowsTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private lateinit var server: FakeServer

    @Before
    fun setUp() {
        server = FakeServer.redFlagged(reports = 5)
        Prefs(app).apply {
            consented = true
            server = this@AndroidFlowsTest.server.url
            apiKey = null
            language = "hi"
        }
    }

    @After
    fun tearDown() = server.close()

    @Test
    fun sharedTextIsCheckedAndTheServersAnswerIsShown() {
        val activity = Robolectric.buildActivity(
            CheckActivity::class.java,
            Intent(app, CheckActivity::class.java).setAction(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_TEXT, "Share the OTP now or your account will be blocked"),
        ).setup().get()

        waitUntil { texts(activity.window.decorView).contains(FakeServer.REPLY) }

        val check = server.requests.first { it.method == "POST" && it.path == "/v1/checks" }
        assertEquals("rf_test", check.apiKey) // signed up once, then used the device key
        assertEquals("text", JSONObject(check.body).getString("type"))
        val poll = server.requests.first { it.path == "/v1/checks/job_1" }
        assertEquals("language=hi", poll.query)
    }

    @Test
    fun sharedAppFileIsSentAsAnApp() {
        val uri = Uri.parse("content://test/wedding_card.pdf.apk")
        shadowOf(app.contentResolver).registerInputStream(uri, ByteArrayInputStream(byteArrayOf(80, 75, 3, 4)))
        val activity = Robolectric.buildActivity(
            CheckActivity::class.java,
            Intent(app, CheckActivity::class.java).setAction(Intent.ACTION_SEND)
                .setType("application/vnd.android.package-archive").putExtra(Intent.EXTRA_STREAM, uri),
        ).setup().get()

        waitUntil { texts(activity.window.decorView).contains(FakeServer.REPLY) }
        val body = JSONObject(server.requests.first { it.path == "/v1/checks" }.body)
        assertEquals("app", body.getString("type"))
        assertEquals("UEsDBA==", body.getString("file_base64"))
    }

    @Test
    fun selectedTextFromTheCopyMenuIsChecked() {
        val activity = Robolectric.buildActivity(
            CheckActivity::class.java,
            Intent(app, CheckActivity::class.java).setAction(Intent.ACTION_PROCESS_TEXT)
                .putExtra(Intent.EXTRA_PROCESS_TEXT, "https://sbi-kyc-update.example/login"),
        ).setup().get()

        waitUntil { texts(activity.window.decorView).contains(FakeServer.REPLY) }
        val body = JSONObject(server.requests.first { it.path == "/v1/checks" }.body)
        assertEquals("link", body.getString("type"))
        assertEquals("https://sbi-kyc-update.example/login", body.getString("url"))
    }

    @Test
    fun keyboardFlagKeyChecksTheCopiedForward() {
        app.getSystemService(ClipboardManager::class.java)
            .setPrimaryClip(ClipData.newPlainText("forward", "Aapka bijli connection kat jayega, OTP batao"))
        val keyboard = Robolectric.setupService(RedFlagKeyboard::class.java)
        val view = keyboard.onCreateInputView()

        buttons(view).first { it.text == app.getString(R.string.kb_check) }.performClick()

        waitUntil { texts(view).contains(FakeServer.REPLY) }
        val body = JSONObject(server.requests.first { it.path == "/v1/checks" }.body)
        assertEquals("Aapka bijli connection kat jayega, OTP batao", body.getString("text"))
    }

    @Test
    fun unknownCallerWithManyReportsGetsAStrongWarning() {
        CallAlerts.lookUpAndWarn(app, "919876543210")

        val title = waitForNotificationTitle()
        assertEquals(app.resources.getQuantityString(R.plurals.call_reported_title, 5, 5), title)
        assertTrue(server.requests.any { it.path == "/v1/numbers/919876543210" })
    }

    @Test
    fun askModeTickTurnsProtectionOnForThatCall() {
        CallAlerts.ask(app, "919876543210")
        val asked = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.single()
        assertEquals(app.getString(R.string.call_ask_title), asked.extras.getString("android.title"))

        // the ✓ button
        CallActionReceiver().onReceive(
            app,
            Intent(CallAlerts.ACTION_TURN_ON).putExtra(CallAlerts.EXTRA_NUMBER, "919876543210"),
        )
        assertEquals(app.resources.getQuantityString(R.plurals.call_reported_title, 5, 5), waitForNotificationTitle())
    }

    @Test
    fun failedLookupStillGivesTheSafetyTipNeverSilence() {
        server.close()
        Prefs(app).server = "http://127.0.0.1:9" // nothing listens here
        CallAlerts.lookUpAndWarn(app, "919876543210")
        assertEquals(app.getString(R.string.call_lookup_failed), waitForNotificationTitle())
    }

    // -- helpers ------------------------------------------------------------------------------

    private fun waitForNotificationTitle(): String {
        var title: String? = null
        waitUntil {
            title = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications
                .lastOrNull()?.extras?.getString("android.title")
                ?.takeIf { it != app.getString(R.string.call_ask_title) }
            title != null
        }
        return title!!
    }

    private fun waitUntil(condition: () -> Boolean) {
        val deadline = System.currentTimeMillis() + 15_000
        while (System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle()
            if (condition()) return
            Thread.sleep(50)
        }
        throw AssertionError("condition not met in time")
    }

    private fun texts(view: View): List<String> = all(view).filterIsInstance<TextView>().map { it.text.toString() }

    private fun buttons(view: View): List<Button> = all(view).filterIsInstance<Button>()

    private fun all(view: View): List<View> =
        if (view is ViewGroup) listOf(view) + (0 until view.childCount).flatMap { all(view.getChildAt(it)) } else listOf(view)
}

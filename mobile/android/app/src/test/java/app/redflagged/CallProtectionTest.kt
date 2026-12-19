package app.redflagged

import android.app.Application
import android.app.NotificationManager
import android.content.Intent
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** "Add Red Flagged to the call": the code, the dialer hand-off, and live warnings. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CallProtectionTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private lateinit var server: FakeServer

    @Before
    fun setUp() {
        server = FakeServer.redFlagged()
        Prefs(app).apply {
            consented = true
            server = this@CallProtectionTest.server.url
            apiKey = null
            language = "en"
        }
    }

    @After
    fun tearDown() = server.close()

    @Test
    fun protectScreenGetsACodeAndOpensTheDialerWithIt() {
        val activity = Robolectric.buildActivity(ProtectCallActivity::class.java).setup().get()
        val code = app.getString(R.string.protect_code, "482913")
        waitUntil { texts(activity.window.decorView).contains(code) }

        buttons(activity.window.decorView).first { it.text == app.getString(R.string.protect_call_button) }.performClick()

        val shadow = shadowOf(activity)
        val dial = shadow.nextStartedActivity
        assertEquals(Intent.ACTION_DIAL, dial.action)
        assertEquals("tel:+918000000000,,482913%23", dial.data.toString())
        val service = shadow.nextStartedService
        assertEquals(CallWatchService::class.java.name, service.component?.className)
        assertEquals("call_ab12", service.getStringExtra(CallWatchService.EXTRA_SESSION))
        assertTrue(server.requests.any { it.path == "/v1/calls/protect" && it.apiKey == "rf_test" })
    }

    @Test
    fun liveWarningsBecomeNotificationsAndWatchingStopsWhenTheCallEnds() {
        val watch = CallWatch(app, Api(Prefs(app)), "call_ab12", "watch_tok")
        assertTrue(watch.pollOnce())
        assertEquals(1, watch.since)
        val shown = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications
        assertEquals(app.getString(R.string.call_live_warn_title), shown.single().extras.getString("android.title"))
        assertTrue(shown.single().extras.getCharSequence("android.text").toString().contains("OTP"))

        assertFalse(watch.pollOnce()) // ENDED
        val poll = server.requests.filter { it.path == "/v1/calls/protect/call_ab12/alerts" }
        assertTrue(poll.all { it.query!!.contains("token=watch_tok") })
    }

    @Test
    fun serverWithoutCallProtectionExplainsInsteadOfFailingSilently() {
        server.close()
        server = FakeServer(mapOf("POST /v1/devices" to { _ -> 201 to """{"api_key":"rf_x","client_id":"d"}""" },
            "POST /v1/calls/protect" to { _ -> 503 to """{"error":"call protection is not set up on this server"}""" }))
        Prefs(app).apply { server = this@CallProtectionTest.server.url; apiKey = null }
        val activity = Robolectric.buildActivity(ProtectCallActivity::class.java).setup().get()
        waitUntil { texts(activity.window.decorView).contains(app.getString(R.string.protect_not_available)) }
    }

    @Test
    fun callWarningScreenOffersToAddRedFlagged() {
        val activity = Robolectric.buildActivity(CallProtectActivity::class.java).setup().get()
        buttons(activity.window.decorView).first { it.text == app.getString(R.string.protect_add_button) }.performClick()
        assertEquals(ProtectCallActivity::class.java.name, shadowOf(activity).nextStartedActivity.component?.className)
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

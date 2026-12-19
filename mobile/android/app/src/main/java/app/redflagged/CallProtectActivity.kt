package app.redflagged

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle

/** Shown from the call warning: what to do now, live listening on a second device, report. */
class CallProtectActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = Prefs(this)
        val number = Logic.phoneDigits(intent.getStringExtra(CallAlerts.EXTRA_NUMBER))
        val ui = Ui(this)
        ui.title(getString(R.string.call_mode_screen_title))
        ui.button(getString(R.string.protect_add_button)) { startActivity(ProtectCallActivity.intent(this)) }
        ui.body(getString(R.string.call_checklist))
        ui.heading(getString(R.string.call_callback))

        ui.heading(getString(R.string.call_live_title))
        ui.note(getString(R.string.call_live_text))
        ui.body(prefs.callPageUrl)
        ui.button(prefs.callPageUrl) { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(prefs.callPageUrl))) }

        if (number != null) {
            ui.button(getString(R.string.report_this_number)) {
                CallAlerts.report(this, number)
                finish()
            }
        }
        ui.button(getString(R.string.done)) { finish() }
        ui.show()
    }
}

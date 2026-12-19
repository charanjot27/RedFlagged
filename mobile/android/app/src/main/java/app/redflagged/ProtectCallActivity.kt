package app.redflagged

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.TextView

/**
 * "Add Red Flagged to the call". Phones do not let apps hear calls, so Red Flagged joins as a third
 * person: the user adds our number to the call (Add call), and the code is typed for them by the
 * dialer. Everyone on the call hears that it is being checked for fraud. Warnings then appear here
 * and as notifications.
 */
class ProtectCallActivity : Activity() {
    private lateinit var ui: Ui
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ui = Ui(this)
        ui.title(getString(R.string.protect_title))
        status = ui.body(getString(R.string.protect_getting_code))
        ui.show()
        val prefs = Prefs(this)
        if (!prefs.consented) {
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }
        val api = Api(prefs)
        Background.run({ api.protectCall() }) { result -> show(result) }
    }

    private fun show(result: Result<ApiJson.Protect>) {
        val ticket = result.getOrElse { error ->
            status.text = if (error is Api.ApiException && error.status == 503) {
                getString(R.string.protect_not_available)
            } else {
                getString(R.string.protect_failed)
            }
            ui.button(getString(R.string.done)) { finish() }
            return
        }
        status.text = getString(R.string.protect_steps)
        ui.heading(getString(R.string.protect_code, ticket.code))
        ui.note(getString(R.string.protect_consent))
        ui.button(getString(R.string.protect_call_button)) {
            CallWatchService.start(this, ticket)
            // ACTION_DIAL only fills in the number: the user still taps Call, then Merge.
            startActivity(Intent(Intent.ACTION_DIAL, Uri.parse(ticket.dial)))
        }
        ui.button(getString(R.string.done)) { finish() }
    }

    companion object {
        fun intent(activity: Activity): Intent = Intent(activity, ProtectCallActivity::class.java)
    }
}

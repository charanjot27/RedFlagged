package app.redflagged

import android.telecom.Call
import android.telecom.CallScreeningService

/**
 * Runs when a number that is not in your contacts calls (Android only asks the caller-ID & spam
 * app about unknown numbers). Red Flagged never blocks or silences a call: it answers Android at
 * once with "let it ring", then warns you with a notification.
 */
class CallScreener : CallScreeningService() {
    override fun onScreenCall(details: Call.Details) {
        respondToCall(details, CallResponse.Builder().build()) // always allow; never block

        if (details.callDirection != Call.Details.DIRECTION_INCOMING) return
        val number = Logic.phoneDigits(details.handle?.schemeSpecificPart) ?: return
        val prefs = Prefs(this)
        if (!prefs.consented) return
        when (prefs.callMode) {
            Logic.CallMode.OFF -> Unit
            Logic.CallMode.ASK -> CallAlerts.ask(this, number)
            Logic.CallMode.ALWAYS -> CallAlerts.lookUpAndWarn(this, number)
        }
    }
}

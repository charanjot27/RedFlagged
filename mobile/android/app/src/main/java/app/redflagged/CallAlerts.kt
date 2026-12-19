package app.redflagged

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Notifications while an unknown number is calling, and what their buttons do. */
object CallAlerts {
    private const val CHANNEL = "unknown_callers"
    private const val NOTIFICATION_ID = 1930
    const val ACTION_TURN_ON = "app.redflagged.CALL_TURN_ON"
    const val ACTION_REPORT = "app.redflagged.CALL_REPORT"
    const val EXTRA_NUMBER = "number"

    /** "Unknown number calling. Turn on Red Flagged for this call?" with a one-tap ✓. */
    fun ask(context: Context, number: String) {
        val notification = builder(context)
            .setContentTitle(context.getString(R.string.call_ask_title))
            .setContentText(context.getString(R.string.call_ask_text))
            .addAction(action(context, ACTION_TURN_ON, number, R.string.call_ask_action))
            .build()
        post(context, notification)
    }

    /** Looks the number up and shows what we know. A failed lookup still gives the safety tip. */
    fun lookUpAndWarn(context: Context, number: String) {
        val app = context.applicationContext
        val api = Api(Prefs(app))
        Background.run({ api.caller(number) }) { result ->
            val caller = result.getOrNull()
            val (title, text) = if (caller == null) {
                app.getString(R.string.call_lookup_failed) to app.getString(R.string.call_generic_text)
            } else {
                when (Logic.callerWarning(caller.reports, caller.warnAt)) {
                    Logic.CallerWarning.REPORTED ->
                        app.resources.getQuantityString(R.plurals.call_reported_title, caller.reports, caller.reports) to
                            app.getString(R.string.call_reported_text)
                    Logic.CallerWarning.FEW_REPORTS ->
                        app.resources.getQuantityString(R.plurals.call_few_reports_title, caller.reports, caller.reports) to
                            app.getString(R.string.call_generic_text)
                    Logic.CallerWarning.NO_REPORTS ->
                        app.getString(R.string.call_no_reports_title) to app.getString(R.string.call_generic_text)
                }
            }
            val notification = builder(app)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(Notification.BigTextStyle().bigText(text))
                .setContentIntent(protectScreen(app, number))
                .addAction(
                    Notification.Action.Builder(null, app.getString(R.string.call_action_protect), protectScreen(app, number))
                        .build(),
                )
                .addAction(
                    Notification.Action.Builder(null, app.getString(R.string.call_action_add), addToCall(app)).build(),
                )
                .addAction(action(app, ACTION_REPORT, number, R.string.call_action_report))
                .build()
            post(app, notification)
        }
    }

    fun report(context: Context, number: String) {
        val app = context.applicationContext
        val api = Api(Prefs(app))
        Background.run({ api.reportCaller(number) }) { result ->
            val notification = builder(app)
                .setContentTitle(app.getString(R.string.app_name))
                .setContentText(
                    if (result.isSuccess) app.getString(R.string.call_reported_thanks) else app.getString(R.string.error_prefix),
                )
                .build()
            post(app, notification)
        }
    }

    private fun builder(context: Context): Notification.Builder {
        ensureChannel(context)
        return Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_flag)
            .setColor(context.getColor(R.color.red))
            .setCategory(Notification.CATEGORY_CALL)
            .setAutoCancel(true)
    }

    private fun post(context: Context, notification: Notification) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (manager.areNotificationsEnabled()) manager.notify(NOTIFICATION_ID, notification)
    }

    private fun ensureChannel(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (manager.getNotificationChannel(CHANNEL) != null) return
        val channel = NotificationChannel(CHANNEL, context.getString(R.string.channel_calls), NotificationManager.IMPORTANCE_HIGH)
        channel.description = context.getString(R.string.channel_calls_desc)
        manager.createNotificationChannel(channel)
    }

    private fun action(context: Context, action: String, number: String, label: Int): Notification.Action {
        val intent = Intent(context, CallActionReceiver::class.java).setAction(action).putExtra(EXTRA_NUMBER, number)
        val pending = PendingIntent.getBroadcast(
            context, action.hashCode(), intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Action.Builder(null, context.getString(label), pending).build()
    }

    /** Opens "Add Red Flagged to the call" (a one-time code, then the dialer). */
    private fun addToCall(context: Context): PendingIntent = PendingIntent.getActivity(
        context,
        2,
        Intent(context, ProtectCallActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun protectScreen(context: Context, number: String): PendingIntent {
        val intent = Intent(context, CallProtectActivity::class.java)
            .putExtra(EXTRA_NUMBER, number)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return PendingIntent.getActivity(
            context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }
}

/** Handles the notification buttons: "✓ Turn on" and "Report scam". */
class CallActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val number = Logic.phoneDigits(intent.getStringExtra(CallAlerts.EXTRA_NUMBER)) ?: return
        when (intent.action) {
            CallAlerts.ACTION_TURN_ON -> CallAlerts.lookUpAndWarn(context, number)
            CallAlerts.ACTION_REPORT -> CallAlerts.report(context, number)
        }
    }
}

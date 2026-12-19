package app.redflagged

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.VibrationEffect
import android.os.Vibrator

/**
 * While a call is protected, asks the server every 2 seconds for new warnings and shows them as
 * loud notifications. Runs as a foreground service so it keeps working while the dialer is open.
 * Stops when the call ends, after 65 minutes, or when the user taps Stop.
 */
class CallWatch(private val context: Context, private val api: Api, private val sessionId: String, private val token: String) {
    var since = 0
        private set

    /** One check. Returns false when watching should stop. */
    fun pollOnce(): Boolean {
        val result = runCatching { api.callWarnings(sessionId, token, since) }.getOrElse { return true }
        for (warning in result.warnings) {
            since = maxOf(since, warning.seq)
            if (warning.level == "WARN" || warning.level == "WATCH") show(warning)
        }
        return result.status != "ENDED"
    }

    private fun show(warning: ApiJson.CallWarning) {
        val danger = warning.level == "WARN"
        val title = context.getString(if (danger) R.string.call_live_warn_title else R.string.call_live_watch_title)
        val notification = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_flag)
            .setColor(context.getColor(R.color.red))
            .setCategory(Notification.CATEGORY_ALARM)
            .setContentTitle(title)
            .setContentText(warning.reason)
            .setStyle(Notification.BigTextStyle().bigText(warning.reason + "\n" + context.getString(R.string.call_callback)))
            .setAutoCancel(true)
            .build()
        val manager = context.getSystemService(NotificationManager::class.java)
        ensureChannel(context)
        if (manager.areNotificationsEnabled()) manager.notify(WARNING_ID + warning.seq, notification)
        if (danger) vibrate()
    }

    private fun vibrate() {
        val vibrator = context.getSystemService(Vibrator::class.java) ?: return
        vibrator.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 400, 200, 400, 200, 800), -1))
    }

    companion object {
        const val CHANNEL = "protected_calls"
        const val WARNING_ID = 4000

        fun ensureChannel(context: Context) {
            val manager = context.getSystemService(NotificationManager::class.java)
            if (manager.getNotificationChannel(CHANNEL) != null) return
            val channel = NotificationChannel(CHANNEL, context.getString(R.string.channel_protected), NotificationManager.IMPORTANCE_HIGH)
            channel.description = context.getString(R.string.channel_protected_desc)
            manager.createNotificationChannel(channel)
        }
    }
}

/** The foreground service that runs [CallWatch] during a protected call. */
class CallWatchService : Service() {
    private var thread: HandlerThread? = null
    private var handler: Handler? = null
    private var stopAt = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        val sessionId = intent?.getStringExtra(EXTRA_SESSION) ?: return stop()
        val token = intent.getStringExtra(EXTRA_TOKEN) ?: return stop()
        goForeground()
        stopAt = System.currentTimeMillis() + MAX_MS
        val watch = CallWatch(applicationContext, Api(Prefs(this)), sessionId, token)
        val worker = HandlerThread("call-watch").also { it.start() }
        thread = worker
        val h = Handler(worker.looper)
        handler = h
        h.post(object : Runnable {
            override fun run() {
                if (System.currentTimeMillis() < stopAt && watch.pollOnce()) {
                    h.postDelayed(this, POLL_MS)
                } else {
                    stopSelf()
                }
            }
        })
        return START_NOT_STICKY
    }

    private fun stop(): Int {
        stopSelf()
        return START_NOT_STICKY
    }

    private fun goForeground() {
        CallWatch.ensureChannel(this)
        val stop = PendingIntent.getService(
            this, 1, Intent(this, CallWatchService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(this, CallWatch.CHANNEL)
            .setSmallIcon(R.drawable.ic_flag)
            .setColor(getColor(R.color.red))
            .setContentTitle(getString(R.string.protect_on_title))
            .setContentText(getString(R.string.protect_on_text))
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, getString(R.string.protect_stop), stop).build())
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(ONGOING_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(ONGOING_ID, notification)
        }
    }

    override fun onDestroy() {
        handler?.removeCallbacksAndMessages(null)
        thread?.quitSafely()
        super.onDestroy()
    }

    companion object {
        const val EXTRA_SESSION = "session"
        const val EXTRA_TOKEN = "token"
        const val ACTION_STOP = "app.redflagged.STOP_CALL_WATCH"
        private const val ONGOING_ID = 3900
        private const val POLL_MS = 2_000L
        private const val MAX_MS = 65 * 60 * 1000L

        fun start(context: Context, protect: ApiJson.Protect) {
            context.startForegroundService(
                Intent(context, CallWatchService::class.java)
                    .putExtra(EXTRA_SESSION, protect.sessionId)
                    .putExtra(EXTRA_TOKEN, protect.watchToken),
            )
        }
    }
}

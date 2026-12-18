package app.redflagged

import android.content.Context
import android.content.SharedPreferences

/** Settings kept on the phone (app-private storage). No message content is stored. */
class Prefs(context: Context) {
    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences("redflagged", Context.MODE_PRIVATE)

    var server: String
        get() = prefs.getString("server", BuildConfig.DEFAULT_SERVER) ?: BuildConfig.DEFAULT_SERVER
        set(value) = prefs.edit().putString("server", value.trim().trimEnd('/')).apply()

    var apiKey: String?
        get() = prefs.getString("api_key", null)
        set(value) = prefs.edit().putString("api_key", value).apply()

    var language: String
        get() = prefs.getString("language", "en") ?: "en"
        set(value) = prefs.edit().putString("language", value).apply()

    var consented: Boolean
        get() = prefs.getBoolean("consented", false)
        set(value) = prefs.edit().putBoolean("consented", value).apply()

    var callMode: Logic.CallMode
        get() = Logic.CallMode.from(prefs.getString("call_mode", null))
        set(value) = prefs.edit().putString("call_mode", value.key).apply()

    /** The web page for live listening on a second phone (the server's call.html). */
    val callPageUrl: String get() = "$server/call.html"
}

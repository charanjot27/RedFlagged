package app.redflagged

import org.json.JSONObject

/** Parses the server's replies. Anything unexpected becomes "not sure", never a clean result. */
object ApiJson {
    data class Submitted(val jobId: String, val done: Boolean)

    data class Result(val done: Boolean, val verdict: String?, val reply: String?, val videoUrl: String?)

    data class Caller(val reports: Int, val warnAt: Int)

    fun submitted(body: String): Submitted {
        val json = JSONObject(body)
        return Submitted(json.getString("job_id"), json.optString("status") == "DONE")
    }

    fun result(body: String): Result {
        val json = JSONObject(body)
        if (json.optString("status") != "DONE") return Result(false, null, null, null)
        val outcome = json.optJSONObject("outcome")
        val verdict = outcome?.optString("verdict")?.takeIf { it.isNotEmpty() }
        val reply = json.optString("reply").takeIf { it.isNotEmpty() }
        val video = json.optJSONObject("media")?.optString("video")?.takeIf { it.isNotEmpty() }
        return Result(true, verdict ?: "NOT_SURE", reply, video)
    }

    fun caller(body: String): Caller {
        val json = JSONObject(body)
        return Caller(json.optInt("reports", 0), json.optInt("warn_at", 3))
    }

    /** A one-time code for "Add Red Flagged to the call". */
    data class Protect(val sessionId: String, val code: String, val joinNumber: String, val dial: String, val watchToken: String)

    data class CallWarning(val seq: Int, val level: String, val reason: String)

    data class CallWarnings(val status: String, val warnings: List<CallWarning>, val next: Int)

    fun protect(body: String): Protect {
        val json = JSONObject(body)
        return Protect(
            json.getString("session_id"),
            json.getString("code"),
            json.getString("join_number"),
            json.getString("dial"),
            json.getString("watch_token"),
        )
    }

    fun callWarnings(body: String): CallWarnings {
        val json = JSONObject(body)
        val list = json.optJSONArray("alerts")
        val warnings = (0 until (list?.length() ?: 0)).mapNotNull { i ->
            list?.optJSONObject(i)?.let { CallWarning(it.optInt("seq"), it.optString("level"), it.optString("reason")) }
        }
        return CallWarnings(json.optString("status", "ENDED"), warnings, json.optInt("next", 0))
    }

    fun apiKey(body: String): String = JSONObject(body).getString("api_key")

    fun error(body: String?): String? =
        runCatching { JSONObject(body ?: "").optString("error").takeIf { it.isNotEmpty() } }.getOrNull()
}

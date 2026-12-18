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

    fun apiKey(body: String): String = JSONObject(body).getString("api_key")

    fun error(body: String?): String? =
        runCatching { JSONObject(body ?: "").optString("error").takeIf { it.isNotEmpty() } }.getOrNull()
}

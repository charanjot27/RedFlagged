package app.redflagged

import android.util.Base64
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * Talks to the Red Flagged server (the same API as the paid API, with a per-device key).
 * Call only from a background thread (see [Background]).
 */
class Api(private val prefs: Prefs) {
    class ApiException(val status: Int, message: String) : IOException(message)

    /** Signs this device up once. The key links the phone to its own checks and nothing else. */
    fun ensureDevice(): String {
        prefs.apiKey?.let { return it }
        val body = request("POST", "/v1/devices", JSONObject(), auth = false)
        return ApiJson.apiKey(body).also { prefs.apiKey = it }
    }

    fun submitText(text: String): ApiJson.Submitted {
        val type = Logic.typeFor(null, null, text)
        val json = JSONObject().put("type", type).put("language", prefs.language)
        if (type == "link") json.put("url", text.trim()) else json.put("text", text)
        return ApiJson.submitted(request("POST", "/v1/checks", json))
    }

    fun submitFile(bytes: ByteArray, fileName: String, mime: String?, caption: String?): ApiJson.Submitted {
        val json = JSONObject()
            .put("type", Logic.typeFor(mime, fileName, null))
            .put("language", prefs.language)
            .put("filename", fileName)
            .put("file_base64", Base64.encodeToString(bytes, Base64.NO_WRAP))
        if (!caption.isNullOrBlank()) json.put("caption", caption)
        return ApiJson.submitted(request("POST", "/v1/checks", json))
    }

    fun result(jobId: String): ApiJson.Result {
        val lang = URLEncoder.encode(prefs.language, "UTF-8")
        return ApiJson.result(request("GET", "/v1/checks/$jobId?language=$lang", null))
    }

    /** Polls until the check is done or the time limit passes (then the answer is "not sure"). */
    fun waitForResult(jobId: String, totalMs: Long = 90_000): ApiJson.Result {
        for (delay in Logic.pollDelaysMs(totalMs)) {
            val result = result(jobId)
            if (result.done) return result
            Thread.sleep(delay)
        }
        return ApiJson.Result(false, null, null, null)
    }

    fun caller(number: String): ApiJson.Caller = ApiJson.caller(request("GET", "/v1/numbers/$number", null))

    fun reportCaller(number: String) {
        request("POST", "/v1/numbers/$number/report", JSONObject())
    }

    /** "Add Red Flagged to the call": a one-time code to dial in with. */
    fun protectCall(): ApiJson.Protect = ApiJson.protect(request("POST", "/v1/calls/protect", JSONObject()))

    fun callWarnings(sessionId: String, watchToken: String, since: Int): ApiJson.CallWarnings {
        val token = URLEncoder.encode(watchToken, "UTF-8")
        return ApiJson.callWarnings(
            request("GET", "/v1/calls/protect/$sessionId/alerts?token=$token&since=$since", null, auth = false),
        )
    }

    private fun request(method: String, path: String, body: JSONObject?, auth: Boolean = true): String {
        val url = URL(prefs.server + path)
        if (url.protocol != "https" && !BuildConfig.DEBUG) {
            throw ApiException(0, "The server address must start with https://")
        }
        val conn = url.openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 10_000
            conn.readTimeout = 30_000
            conn.setRequestProperty("Accept", "application/json")
            if (auth) conn.setRequestProperty("X-Api-Key", ensureDevice())
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val status = conn.responseCode
            val stream = if (status in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (status == 401 && auth) prefs.apiKey = null // the key was removed: sign up again next time
            if (status !in 200..299) throw ApiException(status, ApiJson.error(text) ?: "HTTP $status")
            return text
        } finally {
            conn.disconnect()
        }
    }
}

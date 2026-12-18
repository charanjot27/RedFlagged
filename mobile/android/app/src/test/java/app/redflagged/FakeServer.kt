package app.redflagged

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import java.util.concurrent.CopyOnWriteArrayList

/** A tiny stand-in for the Red Flagged API, answering like the real one (see docs/contract.md). */
class FakeServer(private val routes: Map<String, (Request) -> Pair<Int, String>>) : AutoCloseable {
    data class Request(val method: String, val path: String, val query: String?, val apiKey: String?, val body: String)

    val requests = CopyOnWriteArrayList<Request>()
    private val server = MockWebServer()
    val url: String get() = server.url("/").toString().trimEnd('/')

    init {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = handle(request)
        }
        server.start()
    }

    private fun handle(recorded: RecordedRequest): MockResponse {
        val url = recorded.requestUrl!!
        val request = Request(
            recorded.method.orEmpty(),
            url.encodedPath,
            url.encodedQuery,
            recorded.getHeader("X-Api-Key"),
            recorded.body.readUtf8(),
        )
        requests += request
        val route = routes.entries.firstOrNull { (key, _) ->
            val (method, pattern) = key.split(" ", limit = 2)
            method == request.method && Regex(pattern).matches(request.path)
        }
        val (status, body) = route?.value?.invoke(request) ?: (404 to """{"error":"not found"}""")
        return MockResponse().setResponseCode(status).setHeader("Content-Type", "application/json").setBody(body)
    }

    override fun close() = runCatching { server.shutdown() }.let { }

    companion object {
        const val REPLY = "🚩 DANGER. Do not open this, do not pay, and do not share any OTP or PIN."

        fun redFlagged(reports: Int = 0): FakeServer = FakeServer(
            mapOf(
                "POST /v1/devices" to { _ -> 201 to """{"api_key":"rf_test","client_id":"dev_1"}""" },
                "POST /v1/checks" to { _ -> 202 to """{"job_id":"job_1","status":"RUNNING"}""" },
                "GET /v1/checks/job_1" to { _ ->
                    200 to """{"job_id":"job_1","status":"DONE","outcome":{"verdict":"DANGER"},"reply":"$REPLY","media":{}}"""
                },
                "GET /v1/numbers/\\d+" to { _ -> 200 to """{"status":"X","reports":$reports,"warn_at":3}""" },
                "POST /v1/numbers/\\d+/report" to { _ -> 202 to """{"reports":1}""" },
            ),
        )
    }
}

package app.redflagged

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import android.widget.TextView

/**
 * Checks one item and shows the server's answer. Opened from: Share → Red Flagged, the text
 * selection menu ("Check with Red Flagged"), the keyboard, or the app's own paste button.
 */
class CheckActivity : Activity() {
    private lateinit var ui: Ui
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ui = Ui(this)
        ui.title(getString(R.string.app_name))
        status = ui.body(getString(R.string.checking))
        ui.show()

        val prefs = Prefs(this)
        if (!prefs.consented) {
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }
        val request = readRequest(intent)
        if (request == null || request is Request.TooBig) {
            status.text = getString(if (request == null) R.string.nothing_to_check else R.string.too_big)
            ui.button(getString(R.string.done)) { finish() }
            return
        }
        val api = Api(prefs)
        Background.run({
            val submitted = when (request) {
                is Request.Text -> api.submitText(request.text)
                is Request.File -> api.submitFile(request.bytes, request.name, request.mime, request.caption)
                Request.TooBig -> error("unreachable")
            }
            api.waitForResult(submitted.jobId)
        }) { result -> show(result) }
    }

    private fun show(result: Result<ApiJson.Result>) {
        val answer = result.getOrNull()
        status.text = when {
            answer == null -> getString(R.string.error_prefix) + describe(result.exceptionOrNull())
            !answer.done -> getString(R.string.not_finished)
            else -> answer.reply ?: getString(R.string.not_finished)
        }
        answer?.videoUrl?.let { url ->
            ui.button(getString(R.string.watch_recording)) { openUrl(url) }
        }
        ui.button(getString(R.string.done)) { finish() }
    }

    private fun describe(error: Throwable?): String =
        if (error is Api.ApiException && error.status == 429) "\n\n(429)" else ""

    private fun openUrl(url: String) {
        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    }

    private sealed interface Request {
        data class Text(val text: String) : Request
        class File(val bytes: ByteArray, val name: String, val mime: String?, val caption: String?) : Request
        data object TooBig : Request
    }

    private fun readRequest(intent: Intent): Request? {
        intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString()?.takeIf { it.isNotBlank() }?.let {
            return Request.Text(it)
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT)
        val stream = sharedStream(intent)
        if (stream == null) return text?.takeIf { it.isNotBlank() }?.let { Request.Text(it) }

        val name = displayName(stream) ?: "file"
        val bytes = contentResolver.openInputStream(stream)?.use { input ->
            val out = java.io.ByteArrayOutputStream()
            val buffer = ByteArray(64 * 1024)
            var total = 0
            while (true) {
                val read = input.read(buffer)
                if (read < 0) break
                total += read
                if (total > MAX_FILE_BYTES) return Request.TooBig
                out.write(buffer, 0, read)
            }
            out.toByteArray()
        } ?: return null
        return Request.File(bytes, name, intent.type ?: contentResolver.getType(stream), text)
    }

    private fun sharedStream(intent: Intent): Uri? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        } else {
            @Suppress("DEPRECATION")
            intent.getParcelableExtra(Intent.EXTRA_STREAM)
        }

    private fun displayName(uri: Uri): String? =
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        }

    private companion object {
        const val MAX_FILE_BYTES = 20 * 1024 * 1024
    }
}

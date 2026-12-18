package app.redflagged

import android.app.Activity
import android.os.Bundle

/** Shows a full answer (for example, one that did not fit above the keyboard). */
class ResultActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val ui = Ui(this)
        ui.title(getString(R.string.app_name))
        ui.body(intent.getStringExtra(EXTRA_TEXT).orEmpty())
        ui.button(getString(R.string.done)) { finish() }
        ui.show()
    }

    companion object {
        const val EXTRA_TEXT = "app.redflagged.TEXT"
    }
}

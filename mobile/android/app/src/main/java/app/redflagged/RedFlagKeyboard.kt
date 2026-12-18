package app.redflagged

import android.content.Intent
import android.graphics.Typeface
import android.inputmethodservice.InputMethodService
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/**
 * A simple keyboard with a 🚩 key. Copy any WhatsApp forward or link, tap 🚩, and the answer shows
 * above the keys. The keyboard only reads what you copy or type in the current box; it cannot
 * read other apps' messages, and it never sends anything unless you tap 🚩.
 */
class RedFlagKeyboard : InputMethodService() {
    private var shifted = false
    private var symbols = false
    private lateinit var answer: TextView
    private lateinit var keys: LinearLayout

    override fun onCreateInputView(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(getColor(R.color.keyboard_bg))
        }
        root.addView(strip())
        keys = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(keys)
        drawKeys()
        return root
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        if (!restarting) answer.text = getString(R.string.kb_hint)
    }

    private fun strip(): View {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(6), dp(4), dp(6), dp(4))
        }
        val check = Button(this).apply {
            text = getString(R.string.kb_check)
            isAllCaps = false
            setTextColor(getColor(R.color.surface))
            setBackgroundColor(getColor(R.color.red))
            setOnClickListener { checkCopied() }
        }
        row.addView(check, LinearLayout.LayoutParams(WRAP_CONTENT, dp(44)))
        answer = TextView(this).apply {
            textSize = 14f
            setTextColor(getColor(R.color.ink))
            setPadding(dp(8), 0, 0, 0)
            setOnClickListener { openFullAnswer() }
        }
        val scroll = ScrollView(this).apply { addView(answer) }
        row.addView(scroll, LinearLayout.LayoutParams(0, dp(72), 1f))
        return row
    }

    private fun checkCopied() {
        val prefs = Prefs(this)
        if (!prefs.consented) {
            startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        }
        val selected = currentInputConnection?.getSelectedText(0)?.toString()?.takeIf { it.isNotBlank() }
        val text = selected ?: clipboardText()
        if (text == null) {
            answer.text = getString(R.string.nothing_to_check)
            return
        }
        answer.text = getString(R.string.checking)
        val api = Api(prefs)
        Background.run({ api.waitForResult(api.submitText(text.take(MAX_CHARS)).jobId) }) { result ->
            val done = result.getOrNull()
            answer.text = when {
                done == null -> getString(R.string.error_prefix)
                !done.done -> getString(R.string.not_finished)
                else -> done.reply ?: getString(R.string.not_finished)
            }
            answer.setTypeface(null, if (done?.verdict == "DANGER") Typeface.BOLD else Typeface.NORMAL)
        }
    }

    private fun openFullAnswer() {
        val text = answer.text?.toString().orEmpty()
        if (text.isBlank() || text == getString(R.string.kb_hint)) return
        startActivity(
            Intent(this, ResultActivity::class.java)
                .putExtra(ResultActivity.EXTRA_TEXT, text)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }

    // -- keys ---------------------------------------------------------------------------------

    private fun drawKeys() {
        keys.removeAllViews()
        val rows = if (symbols) SYMBOL_ROWS else LETTER_ROWS
        rows.forEach { row -> keys.addView(keyRow(row.map { if (shifted) it.uppercase() else it })) }
        keys.addView(
            keyRow(
                listOf(if (symbols) "ABC" else "?123", "🌐", ",", " ", ".", "⏎"),
                weights = listOf(1.5f, 1f, 1f, 4f, 1f, 1.5f),
            ),
        )
    }

    private fun keyRow(labels: List<String>, weights: List<Float>? = null): View {
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        labels.forEachIndexed { i, label ->
            val key = Button(this).apply {
                text = if (label == " ") "space" else label
                isAllCaps = false
                textSize = 18f
                setPadding(0, 0, 0, 0)
                setBackgroundColor(getColor(R.color.key))
                setOnClickListener { onKey(label) }
            }
            val params = LinearLayout.LayoutParams(0, dp(48), weights?.get(i) ?: 1f).apply {
                setMargins(dp(2), dp(3), dp(2), dp(3))
            }
            row.addView(key, params)
        }
        return row.apply { layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT) }
    }

    private fun onKey(label: String) {
        val input = currentInputConnection ?: return
        when (label) {
            "⇧" -> {
                shifted = !shifted
                drawKeys()
            }
            "⌫" -> {
                val selected = input.getSelectedText(0)
                if (selected.isNullOrEmpty()) input.deleteSurroundingText(1, 0) else input.commitText("", 1)
            }
            "?123", "ABC" -> {
                symbols = !symbols
                drawKeys()
            }
            "🌐" -> switchToNextInputMethod(false)
            "⏎" -> enter()
            else -> {
                input.commitText(if (shifted) label.uppercase() else label, 1)
                if (shifted) {
                    shifted = false
                    drawKeys()
                }
            }
        }
    }

    private fun enter() {
        val input = currentInputConnection ?: return
        val action = currentInputEditorInfo?.imeOptions?.and(EditorInfo.IME_MASK_ACTION) ?: EditorInfo.IME_ACTION_NONE
        if (action != EditorInfo.IME_ACTION_NONE && action != EditorInfo.IME_ACTION_UNSPECIFIED) {
            input.performEditorAction(action)
        } else {
            input.sendKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_ENTER))
            input.sendKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_ENTER))
        }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private companion object {
        const val MAX_CHARS = 8000
        val LETTER_ROWS = listOf(
            "qwertyuiop".map { it.toString() },
            "asdfghjkl".map { it.toString() },
            listOf("⇧") + "zxcvbnm".map { it.toString() } + listOf("⌫"),
        )
        val SYMBOL_ROWS = listOf(
            "1234567890".map { it.toString() },
            listOf("@", "#", "₹", "&", "-", "+", "(", ")", "/"),
            listOf("*", "\"", "'", ":", ";", "!", "?", "⌫"),
        )
    }
}

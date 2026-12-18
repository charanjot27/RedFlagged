package app.redflagged

import android.app.Activity
import android.graphics.Typeface
import android.util.TypedValue
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/** Small helpers for the app's plain, large-text screens (built in code, no layout files). */
class Ui(private val activity: Activity) {
    val column = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        val pad = dp(20)
        setPadding(pad, pad, pad, pad)
    }

    fun show() {
        activity.setContentView(ScrollView(activity).apply { addView(column) })
    }

    fun dp(value: Int): Int = TypedValue.applyDimension(
        TypedValue.COMPLEX_UNIT_DIP, value.toFloat(), activity.resources.displayMetrics,
    ).toInt()

    fun title(text: CharSequence): TextView = text(text, 24f, bold = true, color = R.color.red)

    fun heading(text: CharSequence): TextView = text(text, 19f, bold = true).also { it.setPadding(0, dp(18), 0, dp(4)) }

    fun body(text: CharSequence): TextView = text(text, 17f)

    fun note(text: CharSequence): TextView = text(text, 15f, color = R.color.muted)

    fun button(label: CharSequence, onClick: () -> Unit): Button = Button(activity).apply {
        text = label
        isAllCaps = false
        textSize = 17f
        setOnClickListener { onClick() }
        column.addView(this, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
    }

    private fun text(value: CharSequence, size: Float, bold: Boolean = false, color: Int = R.color.ink): TextView =
        TextView(activity).apply {
            text = value
            textSize = size
            setTextColor(activity.getColor(color))
            setLineSpacing(0f, 1.15f)
            if (bold) setTypeface(typeface, Typeface.BOLD)
            setTextIsSelectable(!bold)
            column.addView(this, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
        }
}

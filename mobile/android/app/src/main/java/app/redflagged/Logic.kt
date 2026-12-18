package app.redflagged

/**
 * Pure rules shared by every screen. No Android classes here, so they are unit-tested on the JVM.
 * The verdict itself is never decided on the phone: the server's rules decide, the app shows.
 */
object Logic {
    private val urlOnly = Regex("""^\s*(https?://|www\.)\S+\s*$""", RegexOption.IGNORE_CASE)

    /** Digits only; null when it cannot be a phone number (8 to 15 digits). */
    fun phoneDigits(raw: String?): String? {
        val digits = raw.orEmpty().filter { it.isDigit() }
        return if (digits.length in 8..15) digits else null
    }

    /** The API item type for shared content. */
    fun typeFor(mime: String?, fileName: String?, text: String?): String {
        val name = fileName.orEmpty().lowercase()
        val type = mime.orEmpty().lowercase()
        return when {
            text != null -> if (urlOnly.matches(text)) "link" else "text"
            name.endsWith(".apk") || name.endsWith(".xapk") || type == "application/vnd.android.package-archive" -> "app"
            type.startsWith("image/") -> "photo"
            type.startsWith("video/") -> "video"
            else -> "tool"
        }
    }

    /** How the app behaves when an unknown number rings. */
    enum class CallMode(val key: String) {
        ASK("ask"), // a notification asks: turn on Red Flagged for this call?
        ALWAYS("always"), // check every unknown caller automatically
        OFF("off");

        companion object {
            fun from(key: String?): CallMode = entries.firstOrNull { it.key == key } ?: ASK
        }
    }

    /** What to show for a caller lookup. Never "safe": no reports only means none reached us. */
    fun callerWarning(reports: Int, warnAt: Int): CallerWarning = when {
        reports >= warnAt -> CallerWarning.REPORTED
        reports > 0 -> CallerWarning.FEW_REPORTS
        else -> CallerWarning.NO_REPORTS
    }

    enum class CallerWarning { REPORTED, FEW_REPORTS, NO_REPORTS }

    /** Polling schedule for a running check: quick at first, then slower, within a time limit. */
    fun pollDelaysMs(totalMs: Long): List<Long> {
        val delays = mutableListOf<Long>()
        var spent = 0L
        var next = 1000L
        while (spent + next <= totalMs) {
            delays += next
            spent += next
            next = minOf(next + 500L, 4000L)
        }
        return delays
    }
}

package app.redflagged

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LogicTest {
    @Test
    fun phoneDigitsKeepsOnlyRealisticNumbers() {
        assertEquals("919876543210", Logic.phoneDigits("+91 98765-43210"))
        assertEquals("9876543210", Logic.phoneDigits("tel:9876543210"))
        assertNull(Logic.phoneDigits("12345"))
        assertNull(Logic.phoneDigits(null))
        assertNull(Logic.phoneDigits("1234567890123456"))
    }

    @Test
    fun sharedContentGetsTheRightType() {
        assertEquals("link", Logic.typeFor(null, null, "https://sbi-kyc.example/login"))
        assertEquals("link", Logic.typeFor(null, null, "  www.example.com  "))
        assertEquals("text", Logic.typeFor(null, null, "Your KYC is pending https://x.example now"))
        assertEquals("app", Logic.typeFor(null, "wedding_card.pdf.apk", null))
        assertEquals("app", Logic.typeFor("application/vnd.android.package-archive", "file", null))
        assertEquals("photo", Logic.typeFor("image/jpeg", "IMG-1.jpg", null))
        assertEquals("video", Logic.typeFor("video/mp4", "VID-1.mp4", null))
        assertEquals("tool", Logic.typeFor("application/zip", "skill.zip", null))
    }

    @Test
    fun callModeDefaultsToAsking() {
        assertEquals(Logic.CallMode.ASK, Logic.CallMode.from(null))
        assertEquals(Logic.CallMode.ASK, Logic.CallMode.from("nonsense"))
        assertEquals(Logic.CallMode.ALWAYS, Logic.CallMode.from("always"))
        assertEquals(Logic.CallMode.OFF, Logic.CallMode.from("off"))
    }

    @Test
    fun callerWarningNeverClaimsSafety() {
        assertEquals(Logic.CallerWarning.REPORTED, Logic.callerWarning(3, 3))
        assertEquals(Logic.CallerWarning.FEW_REPORTS, Logic.callerWarning(1, 3))
        assertEquals(Logic.CallerWarning.NO_REPORTS, Logic.callerWarning(0, 3))
        assertFalse(Logic.CallerWarning.entries.any { it.name.contains("SAFE") })
    }

    @Test
    fun pollingStaysWithinTheTimeLimit() {
        val delays = Logic.pollDelaysMs(90_000)
        assertTrue(delays.sum() <= 90_000)
        assertEquals(1000L, delays.first())
        assertTrue(delays.all { it <= 4000L })
        assertTrue(Logic.pollDelaysMs(500).isEmpty())
    }
}

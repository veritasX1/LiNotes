package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.ui.fileDetails
import io.github.veritasx1.linotes.ui.humanSize
import io.github.veritasx1.linotes.ui.sizeText
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Card 14beb135: sizes as the language of the app writes them. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SizeTest {
    @Test
    fun inEveryLanguage() {
        assertEquals("566 Bytes", sizeText(566))
        for ((language, small, large) in listOf(Triple("de", "17,7 KB", "1,5 MB"), Triple("en", "17.7 KB", "1.5 MB"), Triple("fr", "17,7 KB", "1,5 MB"))) {
            assertEquals(small, sizeText(18_125, language)); assertEquals(large, sizeText(1_572_864, language))
        }
        assertEquals("1,5 GB", sizeText(1_610_612_736)); assertEquals("1,5 MB", humanSize(1_572_864))
        assertTrue(fileDetails(JSONObject().put("n", "Plan.pdf").put("m", "application/pdf").put("b", 1_572_864)).contains("1,5 MB"))
    }
}

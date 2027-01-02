package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.data.Dates
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime

/** Card 2ee50381: dates as each language writes them, and what is typed is read the same way. */
class DatesTest {
    private val day = LocalDate.of(2026, 10, 5)

    @Test
    fun writtenAndRead() {
        assertEquals(listOf("05.10.2026", "05/10/2026", "10/5/2026", "05/10/2026"), listOf("de", "en", "en-US", "fr").map { Dates.full(day, it) })
        assertEquals(listOf("05.10.26", "05/10/26", "10/5/26", "05/10/26"), listOf("de", "en", "en-US", "fr").map { Dates.compact(day, it) })
        for (language in listOf("de", "en", "en-US", "fr")) {
            assertEquals(language, day, Dates.parse(Dates.full(day, language), language))
            assertEquals(language, day, Dates.parse(" 5.10.26 ", language))          // with dots always day first
            for (bad in listOf("", "5.10.", "31.02.2026", "morgen", "5/10", "13/13/2026")) assertEquals("$language $bad", null, Dates.parse(bad, language))
        }
        assertEquals("05.10.2026 09:05", Dates.stamp(LocalDateTime.of(2026, 10, 5, 9, 5)))
        assertEquals("Mon, 5 Oct 2026", Dates.withWeekday(day, "en"))
        assertEquals(true, Dates.withWeekday(day, "de").startsWith("Mo") && "5. Okt" in Dates.withWeekday(day, "de"))
    }

    /** 03/04 is the third of April except in America; label, writing and reading go together. */
    @Test
    fun theOrderFollowsTheRegion() {
        assertEquals(listOf("en", "en", "en", "en-US", "en-US"), listOf("GB", "DE", "", "US", "PH").map { Dates.style("en", it) })
        assertEquals(listOf("de", "fr"), listOf("de", "fr").map { Dates.style(it, "US") })
        assertEquals(LocalDate.of(2027, 4, 3), Dates.parse("03/04/2027", "en"))
        assertEquals(LocalDate.of(2027, 3, 4), Dates.parse("03/04/2027", "en-US"))
        assertEquals(listOf("Date (DD/MM/YYYY)", "Date (MM/DD/YYYY)"), listOf("en", "en-US").map { Dates.hint("Date (DD/MM/YYYY)", it) })
        assertEquals("Datum (TT.MM.JJJJ)", Dates.hint("Datum (TT.MM.JJJJ)", "de"))
    }
}

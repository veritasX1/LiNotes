package io.github.veritasx1.linotes.data

import io.github.veritasx1.linotes.i18n.I18n
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

/** Dates as each language writes them (card 2ee50381): 05.10.2026 · 05/10/2026, in America 10/5/2026. The short one is [Plans.short]. */
object Dates {
    /** Where the month comes first in English. Everywhere else 03/04 is the third of April. */
    private val monthFirst = setOf("US", "PH", "PR", "GU", "VI", "AS", "MP", "UM")

    /** The country of the device; a language chosen only for this app may come without one. */
    private fun region(): String = java.util.Locale.getDefault().country.ifEmpty {
        runCatching { android.content.res.Resources.getSystem().configuration.locales[0].country }.getOrNull().orEmpty()
    }

    /** The language, and for English the order of day and month: "en-US" has the month first. */
    fun style(language: String = I18n.language(), region: String = region()): String =
        if (language == "en" && region in monthFirst) "en-US" else language

    /** A label that names the order, as [parse] reads it: (DD/MM/YYYY) or (MM/DD/YYYY). */
    fun hint(text: String, style: String = style()): String = if (style == "en-US") text.replace("DD/MM/", "MM/DD/") else text

    fun full(day: LocalDate, language: String = style()): String = when (language) {
        "en-US" -> "${day.monthValue}/${day.dayOfMonth}/${day.year}"
        "en", "fr" -> "%02d/%02d/%d".format(day.dayOfMonth, day.monthValue, day.year)
        else -> "%02d.%02d.%d".format(day.dayOfMonth, day.monthValue, day.year)
    }

    /** With two digits of the year, for lists. */
    fun compact(day: LocalDate, language: String = style()): String = full(day, language).dropLast(4) + "%02d".format(day.year % 100)

    /** Mo., 5. Okt. 2026 · Mon, 5 Oct 2026 · lun. 5 oct. 2026 */
    fun withWeekday(day: LocalDate, language: String = I18n.language()): String {
        val pattern = when (language) { "en" -> "EEE, d MMM yyyy"; "fr" -> "EEE d MMM yyyy"; else -> "EEE, d. MMM yyyy" }
        return day.format(java.time.format.DateTimeFormatter.ofPattern(pattern, java.util.Locale.forLanguageTag(language)))
    }

    fun stamp(moment: LocalDateTime): String = "${full(moment.toLocalDate())} %02d:%02d".format(moment.hour, moment.minute)
    fun stamp(seconds: Double): String = stamp(LocalDateTime.ofInstant(Instant.ofEpochMilli((seconds * 1000).toLong()), ZoneId.systemDefault()))

    /** What somebody typed: with dots always day first, with slashes as the language and the region have it. */
    fun parse(text: String, language: String = style()): LocalDate? = try {
        val slashes = '/' in text
        val (a, b, year) = text.trim().split(if (slashes) "/" else ".").map { it.trim().toInt() }
        val american = slashes && language == "en-US"
        LocalDate.of(if (year < 100) 2000 + year else year, if (american) a else b, if (american) b else a)
    } catch (error: Exception) { null }
}

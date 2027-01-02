package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.i18n.trnIn
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** f5b2cd2e: one card, two cards – in every language. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class CountsTest {
    private val repo = File(System.getProperty("linotes.repo")!!)

    @Test
    fun oneIsSingular() {
        val cases = listOf(Triple("{n} Karte · ", "{n} Karten · ", mapOf("de" to listOf("0 Karten · ", "1 Karte · ", "2 Karten · "), "en" to listOf("0 cards · ", "1 card · ", "2 cards · "), "fr" to listOf("0 carte · ", "1 carte · ", "2 cartes · "))),
            Triple("{n} Treffer", "{n} Treffer", mapOf("de" to listOf("0 Treffer", "1 Treffer", "2 Treffer"), "en" to listOf("0 matches", "1 match", "2 matches"), "fr" to listOf("0 résultat", "1 résultat", "2 résultats"))),
            Triple("{n} Notiz", "{n} Notizen", mapOf("de" to listOf("0 Notizen", "1 Notiz", "2 Notizen"), "en" to listOf("0 notes", "1 note", "2 notes"), "fr" to listOf("0 note", "1 note", "2 notes"))))
        for ((one, many, expected) in cases) for ((language, texts) in expected) {
            val entries = if (language == "de") null else JSONObject(File(repo, "linux/linotes/locale/$language.json").readText())
            assertEquals("$language $many", texts, (0..2).map { trnIn(language, entries, one, many, it) })
        }
    }

    /** Every count goes through trn, and every such text has both forms in both languages. */
    @Test
    fun everyCountKnowsBothForms() {
        val sources = File(repo, "android/app/src/main/java").walk().filter { it.extension == "kt" }.map { it.readText() }.toList()
        val fixed = Regex("""\btr\("[^"]*\{\w+\} (?:Karten?|Treffer|Notiz(?:en)?|weitere Zeilen?|Nachweise?|Änderung(?:en)?)\b[^"]*"""")
        assertEquals(emptyList<String>(), sources.flatMap { text -> fixed.findAll(text).map { it.value } })
        val counted = sources.flatMap { text -> Regex("""\btrn\("((?:[^"\\]|\\.)*)", "((?:[^"\\]|\\.)*)"""").findAll(text).map { it.groupValues[2].replace("\\n", "\n") } }
        assertEquals(true, counted.size >= 7)
        for (language in listOf("en", "fr")) {
            val entries = JSONObject(File(repo, "linux/linotes/locale/$language.json").readText())
            for (text in counted) assertEquals("$language: $text", listOf(true, true), listOf("one", "other").map { entries.optJSONObject(text)?.has(it) == true })
        }
    }
}

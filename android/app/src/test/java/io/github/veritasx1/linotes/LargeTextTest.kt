package io.github.veritasx1.linotes

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.ui.BarButton
import io.github.veritasx1.linotes.ui.CardLines
import io.github.veritasx1.linotes.ui.DialogButton
import io.github.veritasx1.linotes.ui.DialogButtons
import io.github.veritasx1.linotes.ui.Glyph
import io.github.veritasx1.linotes.ui.GroupRow
import io.github.veritasx1.linotes.ui.InlineCalendar
import io.github.veritasx1.linotes.ui.LiNotesTheme
import io.github.veritasx1.linotes.ui.NavBar
import io.github.veritasx1.linotes.ui.PrimaryButton
import io.github.veritasx1.linotes.ui.SearchField
import io.github.veritasx1.linotes.ui.TextButton
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.json.JSONObject
import java.io.File
import java.time.LocalDate

/** Words missing or outside their place. Not [TextLayoutResult.hasVisualOverflow]: for a plain Text it compares with the widest
 *  possible paragraph instead of the text itself and is true for every short word. */
fun TextLayoutResult.cut() = multiParagraph.didExceedMaxLines || getLineBottom(lineCount - 1) > size.height + 1 ||
    (0 until lineCount).any { isLineEllipsized(it) || getLineRight(it) - getLineLeft(it) > size.width + 1 }

/** At 200 % text size nothing is cut off, at 100 % everything keeps its measures (pictures: -Pshots=<folder>). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class LargeTextTest {
    @get:Rule val compose = createComposeRule()
    private val pressed = mutableListOf<String>()

    @Composable private fun Bars() = Column {
        Box(Modifier.testTag("board")) {
            NavBar("", "Aufgaben", {}, actions = { for (g in listOf(Glyph.Search, Glyph.Share, Glyph.Plus, Glyph.More)) BarButton(g, "") {} })
        }
        Box(Modifier.testTag("karte")) { NavBar("Karte", null, null, actions = { TextButton("Fertig", bold = true) {} }) }
    }

    @Composable private fun Buttons() = Column(Modifier.width(270.dp)) {
        DialogButtons(listOf(DialogButton("Abbrechen") { pressed += "nein" }, DialogButton("Sichern", bold = true) { pressed += "ja" }))
    }

    private fun uncut() {
        compose.waitForIdle()
        val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes()
        assertTrue(texts.isNotEmpty())
        for (node: SemanticsNode in texts) {
            val laid = mutableListOf<TextLayoutResult>()
            node.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(laid) ?: continue
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("abgeschnitten: $words", laid.isNotEmpty() && laid.none { it.cut() })
        }
    }

    private fun shot(name: String) = System.getProperty("linotes.shots")?.let { compose.onRoot().captureRoboImage("$it/$name.png") }

    private fun bothButtons() {
        compose.onNodeWithText("Sichern").performClick(); compose.onNodeWithText("Abbrechen").performClick()
        assertEquals(listOf("ja", "nein"), pressed)
    }

    @Test @Config(fontScale = 2f) fun barsGrow() {
        compose.setContent { LiNotesTheme { Bars() } }
        uncut(); shot("kopfzeile_200")
    }

    @Test @Config(fontScale = 2f) fun dialogButtonsStack() {
        compose.setContent { LiNotesTheme { Buttons() } }
        uncut(); shot("dialogknoepfe_200")
        assertTrue(compose.onNodeWithText("Sichern").getUnclippedBoundsInRoot().bottom <= compose.onNodeWithText("Abbrechen").getUnclippedBoundsInRoot().top)
        bothButtons()
    }

    @Test @Config(fontScale = 2f) fun theRestGrows() {
        compose.setContent { LiNotesTheme { Column {
            PrimaryButton("Noch einmal versuchen") {}
            SearchField("", {})
            InlineCalendar(LocalDate.of(2026, 10, 28)) {}
        } } }
        uncut(); shot("knopf_suche_kalender_200")
    }

    /** Every fixed title of a row, in the three languages (dc29d034: „Personen und Einlad…“). */
    private fun rowTitles(): List<String> {
        val german = File("src/main/java").walk().filter { it.extension == "kt" }
            .flatMap { Regex("""GroupRow\(\s*tr\("([^"]+)"""").findAll(it.readText()).map { m -> m.groupValues[1] }.toList() }.toSet()
        assertTrue("nur ${german.size} Titel", german.size > 25)
        val others = listOf("en", "fr").map { JSONObject(File("../../linux/linotes/locale/$it.json").readText()) }
        return (german + others.flatMap { c -> german.mapNotNull { c.opt(it) as? String } }).distinct()
    }

    @Composable private fun Rows(titles: List<String>) = Column(Modifier.verticalScroll(rememberScrollState())) {
        for (title in titles) GroupRow(title, Glyph.Person) {}
    }

    @Test @Config(fontScale = 2f) fun rowTitlesWrapAtLargeType() {
        val titles = rowTitles()
        compose.setContent { LiNotesTheme { Rows(titles) } }
        uncut()
    }

    @Test fun rowTitlesWrapAtNormalType() {
        val titles = rowTitles()
        compose.setContent { LiNotesTheme { Column(Modifier.verticalScroll(rememberScrollState())) {
            Box(Modifier.testTag("kurz")) { GroupRow("Hilfe", Glyph.Person, divider = false) {} }
            for (title in titles) GroupRow(title, Glyph.Person) {}
        } } }
        uncut()
        assertEquals(44f, compose.onNodeWithTag("kurz").getUnclippedBoundsInRoot().let { it.bottom - it.top }.value, 0.5f)
    }

    /** An attachment in a note: name and details never one over the other, both inside the card. */
    @Test fun attachmentLines() {
        fun paint(sp: Float, scale: Float) = android.graphics.Paint().apply { textSize = sp * scale * 3 }
        for (scale in listOf(1f, 1.3f, 2f)) {
            val title = paint(16f, scale).apply { typeface = android.graphics.Typeface.DEFAULT_BOLD }; val sub = paint(13f, scale)
            val lines = CardLines(title, sub, 3f)
            assertTrue("$scale", lines.title + title.fontMetrics.descent <= lines.details + sub.fontMetrics.ascent + 0.01f)
            assertTrue("$scale", lines.title + title.fontMetrics.ascent >= 0 && lines.details + sub.fontMetrics.descent <= lines.height)
            if (scale == 1f) assertEquals(listOf(228f, 105f, 165f), listOf(lines.height, lines.title, lines.details))
        }
    }

    @Test fun normalSizeStaysAsItWas() {
        compose.setContent { LiNotesTheme { Column { Bars(); Box(Modifier.testTag("dialog")) { Buttons() } } } }
        fun height(tag: String) = compose.onNodeWithTag(tag).getUnclippedBoundsInRoot().let { it.bottom - it.top }
        for ((tag, high) in listOf("board" to 44.dp, "karte" to 44.dp, "dialog" to 46.dp)) assertEquals(tag, high.value, height(tag).value, 0.5f)
        assertEquals(compose.onNodeWithText("Sichern").getUnclippedBoundsInRoot().top.value, compose.onNodeWithText("Abbrechen").getUnclippedBoundsInRoot().top.value, 0.5f)
        bothButtons()
    }
}

package io.github.veritasx1.linotes

import android.view.View
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.EditorColors
import io.github.veritasx1.linotes.ui.Hints
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.NotePdf
import io.github.veritasx1.linotes.ui.PLACEHOLDER
import io.github.veritasx1.linotes.ui.RichEditor
import io.github.veritasx1.linotes.ui.Route
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File

/** Note boxes (b51e91a0): info, tip, warning, question. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class HintsTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val shared = JSONObject(File(System.getProperty("linotes.repo")!!, "shared/hinweise/faelle.json").readText())
    private fun b(type: String, text: String = "", collapsed: Boolean = false) = JSONObject().put("t", type).put("x", text).apply { if (collapsed) put("z", true) }
    private fun editor(vararg blocks: JSONObject) = RichEditor(ApplicationProvider.getApplicationContext(),
        EditorColors(0xFF000000.toInt(), 0xFF666666.toInt(), 0xFF999999.toInt(), 0xFFE6A200.toInt(), 0x73FFD83D)) { _, done -> done(null) }.apply {
        layoutParams = android.view.ViewGroup.LayoutParams(1080, android.view.ViewGroup.LayoutParams.WRAP_CONTENT); load(blocks.toList())
        measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)); layout(0, 0, 1080, measuredHeight)
    }
    private fun content(e: RichEditor) = e.toBlocks().map { it.getString("t") + ":" + it.optString("x") + (if (it.optBoolean("z")) "›" else "") }
    private fun at(e: RichEditor, word: String) = e.text!!.indexOf(word)

    @Test
    fun theSharedCases() {
        assertEquals(Hints.KINDS, (0 until 4).map { shared.getJSONArray("arten").getString(it) }.toSet())
        val boxes = shared.getJSONArray("kaesten")
        for (i in 0 until boxes.length()) {
            val case = boxes.getJSONArray(i); val types = List(case.getJSONArray(0).length()) { case.getJSONArray(0).getString(it) }
            assertEquals(types.toString(), case.getJSONArray(1).toString(), JSONArray(types.indices.filter { Hints.begins(types, it) }.map { JSONArray(listOf(it, Hints.end(types, it))) }).toString())
        }
        val folded = shared.getJSONArray("eingeklappt")
        for (i in 0 until folded.length()) {
            val case = folded.getJSONObject(i); val rows = case.getJSONArray("vorher")
            val blocks = List(rows.length()) { rows.getJSONArray(it).let { r -> b(r.getString(0), r.getString(1), r.optBoolean(2)) } }
            val editor = editor(*blocks.toTypedArray()); val seen = case.getJSONArray("sichtbar")
            assertEquals(List(seen.length()) { seen.getString(it) }, editor.text.toString().split("\n"))
            assertEquals("nothing lost", blocks.map { it.optString("t") + it.optString("x") }, editor.toBlocks().map { it.optString("t") + it.optString("x") })
        }
    }

    @Test
    fun typingInABox() {
        val e = editor(b("title", "Reise"), b("info", "Pass"), b("body", "Ende"))
        e.text!!.insert(at(e, "Pass") + 4, "\n"); e.text!!.insert(at(e, "Pass") + 5, "Karte")
        assertEquals(listOf("title:Reise", "info:Pass", "info:Karte", "body:Ende"), content(e))
        e.text!!.insert(at(e, "Karte") + 5, "\n"); e.setSelection(at(e, "Karte") + 6); e.text!!.insert(at(e, "Karte") + 6, "\n")
        assertEquals("an empty line ends the box", listOf("title:Reise", "info:Pass", "info:Karte", "body:", "body:Ende"), content(e))
        val a = at(e, "Pass"); e.setSelection(a); e.text!!.delete(a - 1, a)
        assertEquals("backspace takes it away first", listOf("title:Reise", "body:Pass", "info:Karte"), content(e).take(3))
    }

    @Test
    fun choosingAndLeavingABox() {
        val e = editor(b("title", "Reise"), b("body", "Eins"), b("body", "Zwei"), b("body", "Drei"))
        e.setSelection(at(e, "Eins"), at(e, "Zwei") + 2); e.applyParagraph("warn")
        assertEquals(listOf("title:Reise", "warn:Eins", "warn:Zwei", "body:Drei"), content(e))
        e.toggleFold(at(e, "Eins")); assertEquals("Reise\nEins\nDrei", e.text.toString())
        assertEquals(listOf("title:Reise", "warn:Eins›", "warn:Zwei", "body:Drei"), content(e))
        e.setSelection(at(e, "Eins")); e.applyParagraph("tip")
        assertEquals("a collapsed box changes as a whole", listOf("title:Reise", "tip:Eins›", "tip:Zwei", "body:Drei"), content(e))
        e.applyParagraph("tip"); ShadowLooper.idleMainLooper()
        assertEquals(listOf("title:Reise", "body:Eins", "body:Zwei", "body:Drei"), content(e)); assertTrue("Zwei" in e.text.toString())
        e.setSelection(at(e, "Eins"), at(e, "Zwei") + 2); e.applyParagraph("ask"); e.toggleFold(at(e, "Eins")); e.toggleFold(at(e, "Eins"))
        assertEquals(listOf("title:Reise", "ask:Eins", "ask:Zwei", "body:Drei"), content(e))
        // Headings below a box are still found and collapsed as before.
        val h = editor(b("info", "Kasten"), b("info", "mehr"), b("heading", "Teil"), b("body", "Text"))
        h.toggleFold(at(h, "Teil")); assertEquals("Kasten\nmehr\nTeil", h.text.toString())
    }

    private fun type(e: RichEditor, text: String) { e.setSelection(e.text!!.length); for (c in text) e.text!!.insert(e.selectionEnd, c.toString()) }
    private fun backspace(e: RichEditor) { val at = e.text!!.length; e.setSelection(at); e.text!!.delete(at - 1, at) }
    private fun lineLeft(e: RichEditor, line: Int): Float {
        e.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)); e.layout(0, 0, 1080, e.measuredHeight)
        return e.layout.getPrimaryHorizontal(e.layout.getLineStart(line))
    }

    /** f401f49f: nothing below the box – the empty last line has to keep its own style. Empty normal lines at the end are never kept in the blocks. */
    @Test
    fun atTheVeryEndOfTheNote() {
        for (kind in listOf("ask", "code")) {
            val e = editor(b("title", "A"), b(kind, "Eins")); val left = lineLeft(e, 1)
            type(e, "\n"); assertEquals(listOf("title:A", "$kind:Eins", "$kind:"), content(e))
            assertEquals("$kind: the line above stays where it is", left, lineLeft(e, 1), 0.5f); assertEquals("$kind: the empty one below it", left, lineLeft(e, 2), 0.5f)
            type(e, "Zwei"); assertEquals(listOf("title:A", "$kind:Eins", "$kind:Zwei"), content(e)); assertTrue("nothing invisible is left", PLACEHOLDER !in e.text.toString())
            type(e, "\n\n"); assertEquals("$kind: an empty line ends it", listOf("title:A", "$kind:Eins", "$kind:Zwei"), content(e)); assertEquals("A\nEins\nZwei\n", e.text.toString())
            type(e, "Text"); assertEquals("$kind: what follows is normal", listOf("title:A", "$kind:Eins", "$kind:Zwei", "body:Text"), content(e))
            val f = editor(b("title", "A"), b(kind, "Eins")); type(f, "\n\n\n\nText")
            assertEquals("$kind: more empty lines after it", listOf("title:A", "$kind:Eins", "body:", "body:", "body:Text"), content(f))
        }
        val q = editor(b("title", "A"), b("quote", "Eins")); val left = lineLeft(q, 1)
        type(q, "\n"); assertEquals(left, lineLeft(q, 1), 0.5f); type(q, "Zwei"); assertEquals(listOf("title:A", "quote:Eins", "quote:Zwei"), content(q))
    }

    @Test
    fun backspaceInTheEmptyLastLine() {
        for ((kind, after) in listOf("ask" to "\n", "quote" to "\n", "code" to "")) {
            val e = editor(b("title", "A"), b(kind, "Eins")); type(e, "\n"); backspace(e)
            assertEquals(kind, listOf("title:A", "$kind:Eins"), content(e)); assertEquals(kind, "A\nEins$after", e.text.toString())
            type(e, "x"); assertEquals(kind, if (after.isEmpty()) "code:Einsx" else "body:x", content(e).last())
        }
    }

    @Test
    fun aNoteThatEndsWithAnEmptyLineOfABox() {
        for (kind in listOf("ask", "code", "quote", "check")) {
            val one = lineLeft(editor(b("title", "A"), b(kind, "Eins")), 1)
            val e = editor(b("title", "A"), b(kind, "Eins"), b(kind)); assertEquals(kind, one, lineLeft(e, 1), 0.5f)
            assertEquals("unchanged by opening it", listOf("title:A", "$kind:Eins", "$kind:"), content(e)); type(e, "x")
            assertEquals(listOf("title:A", "$kind:Eins", "$kind:x"), content(e))
        }
    }

    /** 3c55460c: The room above a heading or a box is for its first line only, not for every line it wraps into. */
    @Test
    fun wrappedLinesStayTogether() {
        val long = "Der Zug nimmt höchstens sechs Räder mit und fährt pünktlich ab ".repeat(6)
        for (type in listOf("heading", "subheading") + Hints.KINDS) {
            val e = editor(b("title", "Reise"), b("body", "davor"), b(type, long), b("body", "danach"))
            val lines = e.layout; val first = lines.getLineForOffset(at(e, "Der Zug")); val last = lines.getLineForOffset(at(e, "danach")) - 1
            val high = (first..last).map { lines.getLineBottom(it) - lines.getLineTop(it) }
            assertTrue("$type hat ${high.size} Zeilen", high.size >= 4)
            val middle = high.subList(1, high.size - 1)
            assertEquals("$type: $high", 1, middle.toSet().size); assertTrue("$type: Platz über der ersten Zeile $high", high.first() > middle.first())
            if (type in Hints.KINDS) assertTrue("$type: Platz unter der letzten $high", high.last() > middle.first()) else assertEquals("$type: $high", middle.first(), high.last())
        }
    }

    /** Text and sign must be seen on the tinted ground (WCAG: 4.5 and 3). */
    @Test
    fun readable() {
        fun part(v: Int) = (v / 255.0).let { if (it <= 0.03928) it / 12.92 else Math.pow((it + 0.055) / 1.055, 2.4) }
        fun light(c: Int) = 0.2126 * part(c shr 16 and 255) + 0.7152 * part(c shr 8 and 255) + 0.0722 * part(c and 255)
        fun contrast(a: Int, b: Int) = listOf(light(a), light(b)).sorted().let { (it[1] + 0.05) / (it[0] + 0.05) }
        fun over(top: Int, below: Int): Int { val a = (top ushr 24) / 255.0; return listOf(16, 8, 0).fold(0xFF000000.toInt()) { sum, s -> sum or (((top shr s and 255) * a + (below shr s and 255) * (1 - a)).toInt() shl s) } }
        for (kind in Hints.KINDS) for (dark in listOf(false, true)) {
            val ground = over(Hints.ground(kind, dark), if (dark) 0xFF1C1C1E.toInt() else -1); val text = if (dark) -1 else 0xFF000000.toInt()
            assertTrue("$kind $dark Text", contrast(text, ground) >= 4.5)
            assertTrue("$kind $dark Zeichen", contrast(Hints.color(kind, dark), ground) >= 3.0)
        }
    }

    private val note = listOf(b("title", "Fahrradtour an die Küste"), b("body", "Abfahrt ist um neun am Bahnhof."), b("info", "Der Zug nimmt höchstens sechs Räder mit."),
        b("info", "Karten gibt es am Automaten, die Karte fürs Rad kostet extra."), b("body", "Unterwegs:"), b("tip", "Am Deich ist ein Kiosk mit Bank."), b("warn", "Die Fähre fährt nur bis 17 Uhr.", true),
        b("warn", "Danach hilft nur der Umweg über die Brücke."), b("ask", "Wer bringt das Flickzeug mit?"), b("body", "Zurück sind wir gegen Abend."))

    private fun shot(name: String, dark: Boolean = false, font: Float = 1f) {
        val sync = SyncEngine(ApplicationProvider.getApplicationContext()); sync.startLocal("Erika"); Model.ensureDefaults(sync)
        val id = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now()).put("body", JSONArray(note))).id
        val state = AppState(sync).apply { signedIn = true }; state.push(Route.Editor(id))
        if (dark) org.robolectric.RuntimeEnvironment.setQualifiers("+night")
        if (font != 1f) org.robolectric.RuntimeEnvironment.setFontScale(font)
        compose.setContent { LiNotesApp(state) }; compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/$name.png")
        if (name != "kasten_dunkel") { compose.onNodeWithContentDescription("Format").performClick(); compose.waitForIdle(); compose.onNodeWithText("Warnung").assertExists(); compose.onRoot().captureRoboImage("$out/${name.replace("_hell", "")}_format.png") }
    }
    @Test fun light() = shot("kasten_hell")
    @Test fun dark() = shot("kasten_dunkel", dark = true)
    @Test fun large() = shot("kasten_200", font = 2f)
    /** Card 5ee312db: the format panel stands in the keyboard's place, not above it. */
    @Test fun theFormatPanelReplacesTheKeyboard() {
        val sync = SyncEngine(ApplicationProvider.getApplicationContext()); sync.startLocal("Erika"); Model.ensureDefaults(sync)
        val id = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now()).put("body", JSONArray(note))).id
        val state = AppState(sync).apply { signedIn = true }; state.push(Route.Editor(id))
        var root: android.view.View? = null
        compose.setContent { root = androidx.compose.ui.platform.LocalView.current; LiNotesApp(state) }; compose.waitForIdle()
        fun find(v: android.view.View): io.github.veritasx1.linotes.ui.RichEditor? = v as? io.github.veritasx1.linotes.ui.RichEditor
            ?: (v as? android.view.ViewGroup)?.let { g -> (0 until g.childCount).firstNotNullOfOrNull { find(g.getChildAt(it)) } }
        val editor = find(root!!)!!
        val input = editor.context.getSystemService(android.content.Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
        fun keyboard() = org.robolectric.Shadows.shadowOf(input).isSoftInputVisible
        fun format() { compose.onNodeWithContentDescription("Format").performClick(); compose.waitForIdle() }
        compose.runOnIdle { editor.requestFocus(); editor.setSelection(3); input.showSoftInput(editor, 0) }
        assertTrue("sie schreibt", keyboard())
        format(); assertTrue("Tastatur weg", !keyboard()); assertTrue("ein Tipp holt sie nicht", !editor.showSoftInputOnFocus)
        compose.runOnIdle { editor.setSelection(30) }
        format(); assertTrue("Tastatur zurück", keyboard()); assertTrue(editor.showSoftInputOnFocus)
        // Only looked at the panel: no keyboard jumps up.
        compose.runOnIdle { input.hideSoftInputFromWindow(editor.windowToken, 0) }
        format(); format(); assertTrue("bleibt zu", !keyboard()); assertTrue(editor.showSoftInputOnFocus)
    }

    // On paper the boxes are checked on the phone: Robolectric has no working PdfDocument.
}

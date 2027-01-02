package io.github.veritasx1.linotes

import android.view.View
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.EditorColors
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.RichEditor
import io.github.veritasx1.linotes.ui.Route
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** 4855958f: the headings of a note to jump to; collapsing below another collapsed section. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class OutlineTest {
    private fun editor(vararg blocks: JSONObject): RichEditor {
        val colors = EditorColors(0xFF000000.toInt(), 0xFF666666.toInt(), 0xFF999999.toInt(), 0xFFE6A200.toInt(), 0x73FFD83D)
        val editor = RichEditor(ApplicationProvider.getApplicationContext(), colors) { _, done -> done(null) }
        editor.layoutParams = android.view.ViewGroup.LayoutParams(1080, android.view.ViewGroup.LayoutParams.WRAP_CONTENT)
        editor.load(blocks.toList())
        editor.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
        editor.layout(0, 0, 1080, editor.measuredHeight)
        return editor
    }

    private fun b(type: String, text: String = "", collapsed: Boolean = false) =
        JSONObject().put("t", type).put("x", text).apply { if (collapsed) put("z", true) }
    private fun content(editor: RichEditor) = editor.toBlocks().map { it.getString("t") + ":" + it.optString("x") }

    private val note = listOf(b("title", "Reise"), b("body", "Vorwort"), b("heading", "Anreise", true), b("body", "Zug"), b("subheading", "Umstieg", true), b("body", "Gleis 4"),
        b("divider"), b("heading", ""), b("heading", "Unterkunft"), b("body", "Pension"), b("subheading", "Zimmer"), b("body", "Nummer 7"), b("heading", "Rückreise"), b("body", "Bus"))

    @Test
    fun headingsInOrderAlsoCollapsedOnes() {
        assertEquals(listOf(0 to "Reise", 1 to "Anreise", 2 to "Umstieg", 1 to "Unterkunft", 2 to "Zimmer", 1 to "Rückreise"),
            editor(*note.toTypedArray()).outline().map { it.second to it.third })
    }

    @Test
    fun aHeadingInsideCollapsedSectionsIsOpened() {
        val editor = editor(*note.toTypedArray())
        val before = content(editor)
        val place = editor.outline().first { it.third == "Umstieg" }.first
        val start = editor.showHeading(place)
        assertNotNull(start)
        assertTrue(editor.text!!.startsWith("Umstieg", start!!))
        assertEquals(start, editor.selectionStart)
        assertEquals(before, content(editor))
        // Its own section stays collapsed, only the one around it opened.
        assertEquals(listOf("Umstieg"), editor.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
    }

    @Test
    fun everyHeadingIsFound() {
        for (name in listOf("Reise", "Anreise", "Unterkunft", "Zimmer", "Rückreise")) {
            val editor = editor(*note.toTypedArray())
            val before = editor.toBlocks().map { it.toString() }
            val start = editor.showHeading(editor.outline().first { it.third == name }.first)
            assertTrue(name, editor.text!!.startsWith(name, start!!))
            assertEquals(before, editor.toBlocks().map { it.toString() })
        }
    }

    @Test
    fun collapsingBelowACollapsedSectionTakesTheRightOne() {
        val editor = editor(*note.toTypedArray())
        val before = content(editor)
        editor.toggleFold(editor.text!!.indexOf("Unterkunft"))
        assertEquals(listOf("Anreise", "Umstieg", "Unterkunft"), editor.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
        assertTrue("Pension" !in editor.text.toString() && "Bus" in editor.text.toString())
        assertEquals(before, content(editor))
        editor.toggleFold(editor.text!!.indexOf("Unterkunft"))
        assertTrue("Pension" in editor.text.toString())
        assertEquals(before, content(editor))
    }

    /** What is hidden must survive whatever happens to its heading – and be seen again. */
    @Test
    fun aCollapsedSectionOutlivesItsHeading() {
        val hidden = listOf("body:Zug", "table:", "divider:", "body:Fähre")
        fun case(name: String, first: List<JSONObject> = listOf(b("body", "Vorwort")), edit: (RichEditor) -> Unit): List<String> {
            val editor = editor(b("title", "Reise"), *first.toTypedArray(), b("heading", "Anreise", true), b("body", "Zug"),
                JSONObject().put("t", "table").put("r", org.json.JSONArray("""[["A","B"]]""")), b("divider"), b("body", "Fähre"), b("heading", "Unterkunft", true), b("body", "Pension"))
            edit(editor)
            val saved = content(editor)
            assertTrue("$name: $saved", saved.containsAll(hidden) && "body:Pension" in saved)
            assertEquals("$name, Reihenfolge", hidden, saved.filter { it in hidden })
            org.robolectric.shadows.ShadowLooper.idleMainLooper()
            assertTrue("$name: zu sehen", "Zug" in editor.text.toString() && "Fähre" in editor.text.toString())
            assertEquals("$name, nach dem Aufklappen", saved, content(editor))
            return saved
        }
        fun at(e: RichEditor, word: String) = e.text!!.indexOf(word)
        assertEquals("body:Anreise", case("in Text umgewandelt") { it.setSelection(at(it, "Anreise")); it.applyParagraph("body") }[2])
        case("in Liste umgewandelt") { it.setSelection(at(it, "Anreise")); it.applyParagraph("bullet") }
        assertEquals(listOf("body:Vorwort", "heading:Anreise"), case("Rücktaste") { val a = at(it, "Anreise"); it.setSelection(a); it.text!!.delete(a - 1, a) }.subList(1, 3))
        assertEquals("zweite Rücktaste verbindet", "body:VorwortAnreise", case("zweimal Rücktaste") { e ->
            repeat(2) { val a = at(e, "Anreise"); e.setSelection(a); e.text!!.delete(a - 1, a); org.robolectric.shadows.ShadowLooper.idleMainLooper() } }[1])
        case("ganze Zeile gelöscht") { val a = at(it, "Anreise"); it.text!!.delete(a, a + 8) }
        case("mit der Zeile davor gelöscht") { val a = at(it, "Vorwort"); it.text!!.delete(a, a + 16) }
        // Backspace between two collapsed ones opens the lower one only; the upper stays a collapsed heading.
        val both = editor(b("title", "Reise"), b("heading", "Anreise", true), b("body", "Zug"), b("heading", "Unterkunft", true), b("body", "Pension"))
        val before = content(both); val lower = at(both, "Unterkunft"); both.setSelection(lower); both.text!!.delete(lower - 1, lower)
        assertEquals(before, content(both)); org.robolectric.shadows.ShadowLooper.idleMainLooper(); assertEquals(before, content(both))
        assertEquals("Reise\nAnreise\nUnterkunft\nPension", both.text.toString())
        assertEquals(listOf("Anreise"), both.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
        // Only the words of the heading deleted: still a heading, still collapsed, nothing lost.
        val editor = editor(*note.toTypedArray()); val a = at(editor, "Anreise"); editor.text!!.delete(a, a + 7)
        assertTrue(content(editor).containsAll(listOf("body:Zug", "subheading:Umstieg", "body:Gleis 4")))
        // Typing on in the heading leaves it collapsed.
        val typed = editor(*note.toTypedArray()); typed.text!!.insert(at(typed, "Anreise") + 7, "n"); org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertEquals(listOf("Anreisen", "Umstieg"), typed.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
        assertTrue("Zug" !in typed.text.toString())
    }

    /** Backspace as someone did it: right below the title, note closed and opened again. */
    @Test
    fun backspaceOnlyOpensACollapsedHeading() {
        val editor = editor(b("title", "Reise"), b("heading", "Kapitel", true), b("body", "Eins"), b("body", "Zwei"))
        val at = editor.text!!.indexOf("Kapitel"); editor.setSelection(at); editor.text!!.delete(at - 1, at)
        assertEquals("Reise\nKapitel", editor.text.toString()); assertEquals(listOf("title:Reise", "heading:Kapitel", "body:Eins", "body:Zwei"), content(editor))
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertEquals("Reise\nKapitel\nEins\nZwei", editor.text.toString()); assertEquals(at, editor.selectionStart)
        assertEquals(listOf("title:Reise", "heading:Kapitel", "body:Eins", "body:Zwei"), content(editor(*editor.toBlocks().toTypedArray())))
        // The second one joins it to the title; what was below stays what it was.
        editor.text!!.delete(at - 1, at); org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertEquals(listOf("title:ReiseKapitel", "body:Eins", "body:Zwei"), content(editor))
        assertEquals(listOf("title:ReiseKapitel", "body:Eins", "body:Zwei"), content(editor(*editor.toBlocks().toTypedArray())))
    }

    /** A heading without words cannot be seen: it is never collapsed. */
    @Test
    fun anEmptyHeadingHidesNothing() {
        fun idle() = org.robolectric.shadows.ShadowLooper.idleMainLooper()
        val all = listOf("title:Reise", "heading:", "body:Eins", "body:Zwei")
        for (last in listOf(true, false)) for (oneByOne in listOf(true, false)) {
            val behind = if (last) emptyArray() else arrayOf(b("heading", "Ende"), b("body", "Drei"))
            val name = "letzte Zeile $last, einzeln $oneByOne"
            val editor = editor(b("title", "Reise"), b("heading", "Kapitel", true), b("body", "Eins"), b("body", "Zwei"), *behind)
            val at = editor.text!!.indexOf("Kapitel")
            if (oneByOne) for (end in at + 7 downTo at + 1) { editor.setSelection(end); editor.text!!.delete(end - 1, end); idle() }
            else { editor.setSelection(at, at + 7); editor.text!!.delete(at, at + 7); idle() }
            val expected = all + if (last) emptyList() else listOf("heading:Ende", "body:Drei")
            assertTrue("$name: zu sehen", editor.text!!.contains("Eins\nZwei")); assertEquals(name, at, editor.selectionStart)
            assertEquals(name, expected, content(editor)); assertTrue(name, editor.toBlocks().none { it.optBoolean("z") })
            editor.text!!.insert(at, "Neu"); idle()
            assertTrue("$name: bleibt offen", editor.text!!.contains("Neu\nEins\nZwei"))
        }
        // Notes in which it has already happened, also inside another collapsed section.
        for (empty in listOf("", "  ")) {
            val editor = editor(b("title", "Reise"), b("heading", empty, true), b("body", "Eins"), b("subheading", "", true), b("body", "Zwei"))
            assertTrue(editor.text!!.contains("Eins") && editor.text!!.contains("Zwei"))
            assertTrue(editor.toBlocks().none { it.optBoolean("z") }); assertEquals(5, editor.toBlocks().size)
        }
        val nested = editor(b("title", "Reise"), b("heading", "Kapitel", true), b("subheading", "", true), b("body", "Eins"))
        nested.toggleFold(nested.text!!.indexOf("Kapitel")); assertTrue(nested.text!!.contains("Eins"))
        nested.toggleFold(nested.text!!.indexOf("Kapitel")); assertTrue(!nested.text!!.contains("Eins"))
        assertEquals(listOf("title:Reise", "heading:Kapitel", "subheading:", "body:Eins"), content(nested))
    }

    /** c8d4b53b: a line that is to be seen never belongs to a collapsed section – what the chevron says is true. */
    @Test
    fun aCollapsedHeadingHasNothingBelowIt() {
        fun idle() = org.robolectric.shadows.ShadowLooper.idleMainLooper()
        val rest = listOf("heading:Ende", "body:Drei")
        fun case(name: String, expected: List<String>, cursor: String, second: String = "heading", edit: (RichEditor, (String) -> Int) -> Unit) {
            val editor = editor(b("title", "Reise"), b("heading", "Oben", true), b("body", "Eins"), b(second, "Mitte", true), b("body", "Zwei"), b("heading", "Ende", true), b("body", "Drei"))
            edit(editor) { editor.text!!.indexOf(it) }; idle()
            assertEquals(name, listOf("title:Reise") + expected + rest, content(editor))
            assertTrue("$name: zu sehen", editor.text!!.contains("Eins") && editor.text!!.contains("Zwei"))
            assertEquals("$name: nur das Ende bleibt zu", listOf("Ende"), editor.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
            assertEquals("$name: Cursor", cursor, editor.text!!.substring(editor.selectionStart).substringBefore('\n'))
            // Opened anew, the note looks the same.
            assertEquals(name, editor.text.toString(), editor(*editor.toBlocks().toTypedArray()).text.toString())
        }
        case("verbunden", listOf("heading:ObenMitte", "body:Eins", "body:Zwei"), "Mitte") { e, at ->
            repeat(2) { val i = at("Mitte"); e.setSelection(i); e.text!!.delete(i - 1, i); idle() } }
        case("zu Text gemacht", listOf("heading:Oben", "body:Eins", "body:Mitte", "body:Zwei"), "tte") { e, at -> e.setSelection(at("tte")); e.applyParagraph("body") }
        case("zur Unterüberschrift gemacht", listOf("heading:Oben", "body:Eins", "subheading:Mitte", "body:Zwei"), "tte") { e, at ->
            e.setSelection(at("Mitte")); e.toggleFold(at("Mitte")); e.setSelection(at("tte")); e.applyParagraph("subheading") }
        // An empty line below belongs to no section, a heading of the same rank neither.
        val quiet = editor(b("title", "Reise"), b("heading", "Oben", true), b("body", "Eins"), b("heading", "Mitte"), b("body", "Zwei"))
        quiet.text!!.append("\n"); idle(); quiet.text!!.insert(quiet.text!!.indexOf("Zwei"), "x"); idle()
        assertTrue(!quiet.text!!.contains("Eins")); assertEquals(listOf("Oben"), quiet.toBlocks().filter { it.optBoolean("z") }.map { it.optString("x") })
    }

    /** Between two items: the line break chosen and deleted joins them, backspace takes the marker first. */
    @Test
    fun aChosenLineBreakJoinsListItems() {
        for (type in listOf("bullet", "number", "check", "quote")) for (chosen in listOf(true, false)) {
            val editor = editor(b("title", "Reise"), b(type, "Eins"), b(type, "Zwei"), b(type, "Drei"))
            val at = editor.text!!.indexOf("Zwei")
            if (chosen) editor.setSelection(at - 1, at) else editor.setSelection(at)
            editor.text!!.delete(at - 1, at); org.robolectric.shadows.ShadowLooper.idleMainLooper()
            assertEquals("$type, markiert $chosen", if (chosen) listOf("title:Reise", "$type:EinsZwei", "$type:Drei") else listOf("title:Reise", "$type:Eins", "body:Zwei", "$type:Drei"), content(editor))
        }
        // The line above a collapsed heading keeps its own style too.
        val above = editor(b("title", "Reise"), b("bullet", "Punkt"), b("heading", "Kapitel", true), b("body", "Eins"))
        val at = above.text!!.indexOf("Kapitel"); above.setSelection(at); above.text!!.delete(at - 1, at); org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertEquals(listOf("title:Reise", "bullet:Punkt", "heading:Kapitel", "body:Eins"), content(above))
    }

    /** Lines joined or deleted, in all ways: every line that stays keeps its own style. */
    @Test
    fun joinedLinesLeaveTheOthersAlone() {
        fun case(name: String, expected: List<String>, edit: (RichEditor, (String) -> Int) -> Unit) {
            val editor = editor(b("title", "Reise"), b("body", "Vor"), b("heading", "Mitte"), b("body", "Eins"), b("bullet", "Zwei"), b("body", "Drei"))
            edit(editor) { editor.text!!.indexOf(it) }; org.robolectric.shadows.ShadowLooper.idleMainLooper()
            assertEquals(name, expected, content(editor))
        }
        val rest = listOf("body:Eins", "bullet:Zwei", "body:Drei")
        case("Überschrift verbunden", listOf("title:Reise", "body:VorMitte") + rest) { e, at -> e.text!!.delete(at("Mitte") - 1, at("Mitte")) }
        case("Zeile darunter verbunden", listOf("title:Reise", "body:Vor", "heading:MitteEins", "bullet:Zwei", "body:Drei")) { e, at -> e.text!!.delete(at("Eins") - 1, at("Eins")) }
        case("ganze Zeile weg", listOf("title:Reise", "body:Vor") + rest) { e, at -> e.text!!.delete(at("Mitte"), at("Eins")) }
        case("zwei Zeilen weg", listOf("title:Reise") + rest) { e, at -> e.text!!.delete(at("Vor"), at("Eins")) }
        case("quer über zwei Zeilen", listOf("title:Reise", "body:Vtte") + rest) { e, at -> e.text!!.delete(at("or"), at("tte")) }
        case("quer überschrieben", listOf("title:Reise", "body:Vxtte") + rest) { e, at -> e.text!!.replace(at("or"), at("tte"), "x") }
        case("Zeile mit Umbruch ersetzt", listOf("title:Reise", "body:Vor", "heading:Neu") + rest) { e, at -> e.text!!.replace(at("Mitte"), at("Eins"), "Neu\n") }
        case("Zeile vor der Liste weg", listOf("title:Reise", "body:Vor", "heading:Mitte", "bullet:Zwei", "body:Drei")) { e, at -> e.text!!.delete(at("Eins"), at("Zwei")) }
        case("erster Listenpunkt verliert nur sein Zeichen", listOf("title:Reise", "body:Vor", "heading:Mitte", "body:Eins", "body:Zwei", "body:Drei")) { e, at ->
            e.setSelection(at("Zwei")); e.text!!.delete(at("Zwei") - 1, at("Zwei")) }
        val divided = editor(b("title", "Reise"), b("divider"), b("heading", "Mitte"), b("body", "Eins"))
        val at = divided.text!!.indexOf("Mitte"); divided.setSelection(at); divided.text!!.delete(at - 1, at)
        assertEquals(listOf("title:Reise", "heading:Mitte", "body:Eins"), content(divided))
    }

    /** b078c9e1: Enter that ends a list or a code block, opens a heading or makes a divider leaves the lines below alone. */
    @Test
    fun anEnterTakenBackLeavesTheNextLineAlone() {
        fun idle() = org.robolectric.shadows.ShadowLooper.idleMainLooper()
        fun enter(e: RichEditor, at: Int) { e.setSelection(at); e.text!!.insert(at, "\n"); idle() }
        for (type in listOf("bullet", "dash", "number", "check", "code")) for (next in listOf("body", "heading", "quote")) {
            val e = editor(b("title", "Reise"), b(type, "Eins"), b(next, "Ende"), b("body", "Mehr"))
            enter(e, e.text!!.indexOf("Eins") + 4); enter(e, e.text!!.indexOf("Ende") - 1)
            assertEquals("$type vor $next", listOf("title:Reise", "$type:Eins", "body:", "$next:Ende", "body:Mehr"), content(e))
        }
        val folded = editor(b("title", "Reise"), b("heading", "Oben", true), b("body", "Zug"), b("heading", "Unten"), b("body", "Bus"))
        enter(folded, folded.text!!.indexOf("Oben") + 4)
        assertTrue(content(folded).toString(), content(folded).containsAll(listOf("heading:Oben", "body:Zug", "heading:Unten", "body:Bus")))
        val divided = editor(b("title", "Reise"), b("body", "---"), b("heading", "A"), b("bullet", "B"), b("bullet", "C"))
        enter(divided, divided.text!!.indexOf("---") + 3)
        assertEquals(listOf("title:Reise", "divider:", "body:", "heading:A", "bullet:B", "bullet:C"), content(divided))
    }

    /** The underline of the word being typed belongs to the keyboard, not to the note. */
    @Test
    fun theUnderlineWhileTypingIsNoFormatting() {
        val editor = editor(b("title", "Reise"), b("body", ""))
        editor.setSelection(editor.text!!.length)
        val keyboard = editor.onCreateInputConnection(android.view.inputmethod.EditorInfo())!!
        keyboard.setComposingText("Bahnhof", 1)
        val at = editor.text!!.indexOf("Bahnhof")
        assertTrue("the keyboard underlines", editor.text!!.getSpans(at, at + 7, android.text.style.UnderlineSpan::class.java).isNotEmpty())
        assertTrue("u" !in editor.activeInline())
        assertTrue(editor.toBlocks().toString(), editor.toBlocks().none { it.has("s") })
        editor.applyParagraph("heading"); keyboard.finishComposingText()
        assertTrue(editor.toBlocks().toString(), editor.toBlocks().none { it.has("s") } && "heading:Bahnhof" in content(editor))
        // Chosen by the person: stays, also while the keyboard works on the same word.
        editor.setSelection(at, at + 7); editor.toggleInline("u"); editor.setSelection(at + 7); keyboard.setComposingRegion(at, at + 7)
        assertTrue("u" in editor.activeInline()); assertTrue(editor.toBlocks().any { it.has("s") })
        editor.setSelection(at, at + 7); editor.toggleInline("u")
        assertTrue(editor.toBlocks().toString(), editor.toBlocks().none { it.has("s") })
    }

    @get:org.junit.Rule val compose = androidx.compose.ui.test.junit4.createComposeRule()

    @Test
    @Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
    fun inTheMenuOnlyWithTheExtraTools() {
        val sync = SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) }
        val long = (1..30).map { b("body", "Zeile $it") }
        val id = sync.put("note", JSONObject().put("folder", "").put("body", org.json.JSONArray(note + long + b("heading", "Packliste") + long))
            .put("created", Model.now()).put("modified", Model.now())).id
        val state = AppState(sync).apply { signedIn = true; push(Route.Editor(id)) }
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Mehr").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Gliederung …").assertDoesNotExist()
        compose.onNodeWithText("Abbrechen").performClick()
        sync.proFeatures = true
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Mehr").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Gliederung …").performClick()
        compose.waitForIdle()
        captureScreenRoboImage("${System.getProperty("linotes.shots") ?: "build/shots"}/gliederung.png")
        compose.onNodeWithText("Packliste").performClick()
        compose.waitForIdle(); org.robolectric.shadows.ShadowLooper.idleMainLooper(); compose.waitForIdle()
        compose.onRoot().captureRoboImage("${System.getProperty("linotes.shots") ?: "build/shots"}/gliederung_ziel.png")
        assertEquals("what is in the note stays", (note + long + b("heading", "Packliste") + long).map { it.toString() },
            sync.get(id)!!.data.getJSONArray("body").let { a -> (0 until a.length()).map { a.getJSONObject(it).toString() } })
    }
}

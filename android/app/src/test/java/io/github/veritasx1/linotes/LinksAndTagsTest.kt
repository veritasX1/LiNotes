package io.github.veritasx1.linotes

import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.Route
import io.github.veritasx1.linotes.ui.notesFor
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** a4cbb82d: which notes link here. 3644f8a0: tags with levels. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class LinksAndTagsTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }

    private fun note(title: String, text: String = "", link: String? = null) = sync.put("note", JSONObject()
        .put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now())
        .put("body", JSONArray().put(JSONObject().put("t", "title").put("x", title)).put(JSONObject().put("t", "body").put("x", text)
            .apply { if (link != null) put("s", JSONArray().put(JSONArray().put(0).put(text.length).put("n:$link"))) })))
    private fun titles(id: String) = Model.linkedFrom(sync.all("note"), id).map { Model.title(it) }.sorted()

    @Test
    fun linkedFrom() {
        val target = note("Gartenplan")
        val a = note("Einkauf", "Gartenplan", target.id)
        note("Nichts damit zu tun", "Gartenplan")
        val gone = note("Alt", "Gartenplan", target.id)
        val locked = note("Geheim", "Gartenplan", target.id)
        assertEquals(listOf("Alt", "Einkauf", "Geheim"), titles(target.id))
        sync.update(gone.id) { it.put("trashed", Model.now()) }
        sync.update(locked.id) { it.remove("body"); it.put("enc", JSONObject()).put("title", "Geheim") }
        assertEquals(listOf("Einkauf"), titles(target.id))
        assertEquals(emptyList<String>(), titles(a.id))

        val state = AppState(sync).apply { signedIn = true }
        state.push(Route.Editor(target.id))
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNodeWithText("Verlinkt von").assertExists()
        compose.onRoot().captureRoboImage("$out/verlinkt_von.png")
        compose.onNodeWithText("Einkauf").performScrollTo().performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Verlinkt von").assertDoesNotExist()
    }

    /** 694eaa2d: links to a heading. */
    @Test
    fun linkToAHeading() {
        fun b(type: String, text: String, folded: Boolean = false) = JSONObject().put("t", type).put("x", text).apply { if (folded) put("z", true) }
        fun long(title: String, vararg blocks: JSONObject) = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now())
            .put("body", JSONArray(listOf(b("title", title)) + blocks)))
        val target = long("Reise", *(1..30).map { b("body", "Zeile $it") }.toTypedArray(), b("heading", "Vorbereitung", true), b("body", "Text"), b("subheading", "Packliste"), b("body", "Flickzeug"))
        val locked = long("Geheim", b("heading", "Packliste geheim"))
        sync.update(locked.id) { it.remove("body"); it.put("enc", JSONObject()).put("title", "Geheim") }
        long("Garten", b("heading", "Packen der Beete"))
        fun found(query: String) = Model.headingChoices(sync.all("note"), query).map { Model.title(it.note) + ">" + it.heading }.sorted()
        assertEquals(listOf("Garten>Packen der Beete", "Reise>Packliste"), found("pack")); assertEquals(emptyList<String>(), found("p"))
        assertEquals(listOf("Reise>Packliste", "Reise>Vorbereitung"), found("rei#")); assertEquals(listOf("Reise>Packliste"), found("Reise#pack"))

        // Made in the editor, saved, loaded; the title of the note stays current.
        val colors = io.github.veritasx1.linotes.ui.EditorColors(0xFF000000.toInt(), 0xFF666666.toInt(), 0xFF999999.toInt(), 0xFFE6A200.toInt(), 0x73FFD83D)
        fun editor() = io.github.veritasx1.linotes.ui.RichEditor(ApplicationProvider.getApplicationContext(), colors) { _, done -> done(null) }
        val made = editor(); made.load(listOf(b("title", "Plan"), b("body", "siehe ")))
        made.setSelection(made.text!!.length); made.text!!.append(">>"); made.text!!.append("pack"); made.setSelection(made.text!!.length)
        made.finishLink(target.id, "Reise", "Packliste")
        val saved = made.toBlocks()
        assertEquals("siehe Reise › Packliste ", saved[1].getString("x"))
        assertEquals(listOf("n:${target.id}", "nh:Packliste"), saved[1].getJSONArray("s").let { s -> (0 until s.length()).map { s.getJSONArray(it).getString(2) } })
        val again = editor().apply { noteTitle = { "Radreise" } }; again.load(saved)
        assertEquals("siehe Radreise › Packliste ", again.toBlocks()[1].getString("x"))
        assertEquals("Packliste", again.text!!.getSpans(0, again.text!!.length, io.github.veritasx1.linotes.ui.NoteLinkSpan::class.java).single().heading)
        val plain = editor(); plain.load(listOf(b("title", "Plan"), JSONObject().put("t", "body").put("x", "Reise").put("s", JSONArray("[[0,5,\"n:${target.id}\"]]"))))
        assertEquals("a link to the note itself stays one", 1, plain.toBlocks()[1].getJSONArray("s").length())

        // Opened: at the heading, although it lies in a collapsed section; renamed: the note opens and says so.
        val state = AppState(sync).apply { signedIn = true }
        state.push(Route.Editor(target.id, "Packliste")); compose.setContent { LiNotesApp(state) }; compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/link_ueberschrift.png")
        // A long note, the heading far below in a collapsed section: it is at the top right after opening.
        val far = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now()).put("body", org.json.JSONArray(
            listOf(b("title", "Lang")) + (1..40).map { b("body", "Zeile $it") } + b("heading", "Teil", true) + b("body", "davor") + b("subheading", "Weit unten") + (1..40).map { b("body", "Danach $it") }))).id
        state.pop(); compose.waitForIdle(); state.push(Route.Editor(far, "Weit unten")); compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/link_weit_unten.png")
        val scrolled = compose.onAllNodes(androidx.compose.ui.test.SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsProperties.VerticalScrollAxisRange)).fetchSemanticsNodes()
            .map { it.config[androidx.compose.ui.semantics.SemanticsProperties.VerticalScrollAxisRange].let { r -> r.value() to r.maxValue() } }.maxBy { it.second }
        assertTrue("at the heading: $scrolled", scrolled.first > scrolled.second * 0.4f && scrolled.first < scrolled.second * 0.75f)
        state.pop(); compose.waitForIdle(); state.push(Route.Editor(target.id, "Gibt es nicht")); compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/link_ueberschrift_weg.png")
        assertEquals(Route.Editor(target.id, "Gibt es nicht"), state.route)
    }

    @Test
    fun levels() {
        val a = note("LiNotes", "#Projekt/LiNotes und #haus")
        note("Prevux", "#projekt/prevux/doku, dann Schluss.")
        note("Nur oben", "#projekt")
        note("Anderes", "#projekte")
        assertEquals(setOf("projekt/linotes", "haus"), Model.tags(a))
        assertEquals(setOf("a", "b/c"), Model.tags(note("Rand", "#a/ und #b/c. https://example.org/#anker"))) // a slash alone is no level
        assertEquals(listOf("LiNotes", "Nur oben", "Prevux"), notesFor(sync, "tag:projekt").first.map { Model.title(it) }.sorted())
        assertEquals(listOf("Prevux"), notesFor(sync, "tag:projekt/prevux").first.map { Model.title(it) })
        assertEquals(listOf("projekt" to listOf("projekt/linotes", "projekt/prevux", "projekt/prevux/doku"), "projekte" to emptyList()),
            Model.tagTree(setOf("projekt/linotes", "projekt/prevux/doku", "projekte")))
        assertTrue(Model.tagWithin("projekt", "projekt")); assertFalse(Model.tagWithin("projekte", "projekt"))

        val state = AppState(sync).apply { signedIn = true }
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNodeWithText("#haus").performScrollTo()
        compose.onRoot().captureRoboImage("$out/tags_ebenen.png")
        compose.onNodeWithText("prevux/doku").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Prevux").assertExists()
    }

    /** 34ea608b: "Heute" opens the one there is, also under another title, and makes a new one only if there is none. */
    @Test
    fun today() {
        val state = AppState(sync).apply { signedIn = true }
        val day = java.time.LocalDate.of(2026, 12, 31)
        fun days() = sync.all("note").filter { it.data.has("day") }
        io.github.veritasx1.linotes.ui.openToday(state, day)
        val first = days().single()
        assertTrue(Model.title(first).contains("2026"))
        assertEquals("the same on every device of mine", Model.dayId(day, sync.userId), first.id)
        assertEquals(Model.privateFolder(sync.userId), first.data.getString("folder"))
        sync.update(first.id) { it.put("body", JSONArray().put(JSONObject().put("t", "title").put("x", "Silvester"))) }
        io.github.veritasx1.linotes.ui.openToday(state, day)
        assertEquals(listOf(first.id), days().map { it.id })
        val diary = sync.put("folder", JSONObject().put("name", "Tagebuch").put("order", 5))
        sync.dayFolder = diary.id
        io.github.veritasx1.linotes.ui.openToday(state, day) // still today's, although the folder is another now
        assertEquals(1, days().size)
        io.github.veritasx1.linotes.ui.openToday(state, day.plusDays(1))
        assertEquals(diary.id, days().single { it.id != first.id }.data.getString("folder"))
        sync.update(first.id) { it.put("trashed", Model.now()) }
        io.github.veritasx1.linotes.ui.openToday(state, day)
        assertEquals(3, days().size)
        sync.delete(diary.id) // the folder is gone: back to the private one, not lost
        io.github.veritasx1.linotes.ui.openToday(state, day.plusDays(2))
        assertEquals(Model.privateFolder(sync.userId), days().maxByOrNull { it.data.getString("day") }!!.data.getString("folder"))

        compose.setContent { LiNotesApp(AppState(sync).apply { signedIn = true }) }
        compose.waitForIdle()
        compose.onNodeWithText("Heute").assertExists()
        compose.onRoot().captureRoboImage("$out/tagesnotiz.png")
    }
}

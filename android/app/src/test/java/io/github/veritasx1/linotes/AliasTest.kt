package io.github.veritasx1.linotes

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.isFocused
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.Route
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

/** 40fa387d: a note is found by its other names, too; the link shows the real title. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class AliasTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }
    private fun note(title: String, more: JSONObject.() -> Unit = {}) = sync.put("note", JSONObject().put("folder", "")
        .put("body", JSONArray().put(JSONObject().put("t", "title").put("x", title))).put("created", Model.now()).put("modified", Model.now()).apply(more))

    @Test
    fun whatIsTyped() {
        fun typed(text: String) = JSONObject().also { Model.setAliases(it, text) }
        assertEquals("""["Einkauf","Vorräte"]""", typed(" Einkauf ,, Vorräte, einkauf ,").getJSONArray("aliases").toString())
        assertFalse(typed(" , ").has("aliases"))
        assertEquals(10, typed((1..30).joinToString(",")).getJSONArray("aliases").length())
        assertEquals(80, typed("x".repeat(500)).getJSONArray("aliases").getString(0).length)
        val data = JSONObject().put("aliases", JSONArray(listOf("alt")))
        Model.setAliases(data, ""); assertFalse(data.has("aliases"))
    }

    @Test
    fun foundByThem() {
        val list = note("Wochenliste") { put("aliases", JSONArray(listOf("Einkauf", "Vorräte"))) }
        note("Garten")
        val all = sync.all("note")
        assertEquals(listOf(list.id), all.filter { Model.noteMatches(it, "vorr") }.map { it.id })
        assertEquals(listOf(list.id), Model.linkChoices(all, null, "EINK").map { it.id })
        assertEquals("Wochenliste", Model.title(Model.linkChoices(all, null, "eink").single()))
        assertEquals(listOf(list.id), all.filter { Model.noteMatches(it, "wochen") }.map { it.id })
        assertEquals(emptyList<String>(), all.filter { Model.noteMatches(it, "nichts davon") }.map { it.id })
    }

    @Test
    fun somethingElseInTheField() {
        for (wrong in listOf("Text", 5, JSONObject(), JSONArray(listOf(1, JSONObject.NULL, "  ", JSONObject()))))
            assertEquals(emptyList<String>(), Model.aliases(note("T") { put("aliases", wrong) }))
    }

    /** Two phones wrote into the note of a day: the copy is not a second note of that day. */
    @Test
    fun aCopyIsNotTheNoteOfTheDay() {
        val daily = note("31.12.2026") { put("day", "2026-12-31") }
        sync.keepCopy(daily, JSONObject(daily.data.toString()))
        assertEquals(2, sync.all("note").count { Model.title(it).startsWith("31.12.2026") })
        assertEquals(listOf(daily.id), sync.all("note").filter { it.data.has("day") }.map { it.id })
    }

    @Test
    fun givenInTheMenu() {
        val id = note("Wochenliste").id
        val state = AppState(sync).apply { signedIn = true; push(Route.Editor(id)) }
        compose.setContent { LiNotesApp(state) }
        fun open() { compose.waitForIdle(); compose.onNodeWithContentDescription("Mehr").performClick(); compose.waitForIdle(); compose.onNodeWithText("Alternative Titel …").performClick(); compose.waitForIdle() }
        open()
        compose.onNodeWithText("z. B. Einkauf, Vorräte").assertExists()
        compose.onNode(hasSetTextAction() and isFocused()).performTextInput("Einkauf, Vorräte")
        compose.waitForIdle()
        captureScreenRoboImage("$out/alternative_titel.png")
        compose.onNodeWithText("Sichern").performClick()
        compose.waitForIdle()
        assertEquals(listOf("Einkauf", "Vorräte"), Model.aliases(sync.get(id)!!))
        assertTrue(Model.title(sync.get(id)!!) == "Wochenliste")
        open()
        compose.onNodeWithText("Einkauf, Vorräte").assertExists()
    }
}

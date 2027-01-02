package io.github.veritasx1.linotes

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.LiNotesTheme
import io.github.veritasx1.linotes.ui.MoveSheet
import io.github.veritasx1.linotes.ui.Route
import io.github.veritasx1.linotes.ui.newNote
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

/** Cards 448bd832 (the back button names the page it leads to) and f39f064f (a new folder while moving a note). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class WayBackTest {
    @get:Rule val compose = createComposeRule()
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }
    private val state by lazy { AppState(sync).apply { signedIn = true } }
    private val own by lazy { Model.privateFolder(sync.userId) }

    private fun folder(name: String, parent: String? = null) = sync.put("folder", JSONObject().put("name", name).put("order", 1).put("parent", parent)).id
    private fun note(title: String, folder: String = own) = sync.put("note", JSONObject().put("folder", folder).put("created", Model.now())
        .put("modified", Model.now()).put("body", JSONArray().put(JSONObject().put("t", "title").put("x", title))))
    private fun folders(name: String) = sync.all("folder").filter { it.data.optString("name") == name }

    /** The back button says [label], and a tap leads to [to]. */
    private fun back(label: String, to: Route) {
        compose.waitForIdle()
        compose.onNode(hasText(label) and hasClickAction()).assertIsDisplayed().performClick()
        compose.waitForIdle()
        assertEquals(to, state.route)
    }
    private fun app(vararg way: Route) { way.forEach { state.push(it) }; compose.setContent { LiNotesApp(state) }; compose.waitForIdle() }

    @Test
    fun aNewNoteFromTheStartLeadsBackToTheFolders() {
        app()
        compose.runOnUiThread { newNote(state, null) }
        back("Ordner", Route.Folders)
    }

    @Test
    fun aNoteLeadsBackToItsFolderOrToAllNotes() {
        val id = note("Packliste", folder("Urlaub")).id
        app(Route.NoteList("all"), Route.Editor(id))
        back("Alle Notizen", Route.NoteList("all"))
    }

    @Test
    fun aSubfolderLeadsBackToTheFolderAbove() {
        val above = folder("Reisen"); val below = folder("Norwegen", above)
        app(Route.NoteList("folder:$above"), Route.NoteList("folder:$below"))
        back("Reisen", Route.NoteList("folder:$above"))
        back("Ordner", Route.Folders)
    }

    @Test
    fun aListInAFolderLeadsBackToTheFolder() {
        val above = folder("Reisen")
        val list = sync.put("list", JSONObject().put("name", "Drogerie").put("folder", above)).id
        app(Route.NoteList("folder:$above"), Route.ListDetail(list))
        back("Reisen", Route.NoteList("folder:$above"))
    }

    @Test
    fun aNoteOpenedFromANoteLeadsBackToIt() {
        val first = note("Urlaub").id; val second = note("Packliste").id
        app(Route.Editor(first), Route.Editor(second))
        back("Urlaub", Route.Editor(first))
    }

    private fun sheet(note: SyncObject): () -> Int {
        var done by mutableIntStateOf(0)
        compose.setContent { LiNotesTheme { if (done == 0) MoveSheet(state, note) { done++ } } }
        compose.waitForIdle()
        return { done }
    }
    private fun tap(text: String) { compose.onNodeWithText(text).performClick(); compose.waitForIdle() }

    @Test
    fun aNewFolderTakesTheNote() {
        val note = note("Packliste")
        val done = sheet(note)
        compose.onNode(isDialog()).captureRoboImage("${System.getProperty("linotes.shots") ?: "build/shots"}/verschieben_neuer_ordner.png")
        tap("Neuer Ordner …")
        assertTrue("nothing is made before the name", folders("Urlaub").isEmpty())
        compose.onNode(hasSetTextAction()).performTextInput("Urlaub")
        tap("Sichern")
        assertEquals(1, done())
        compose.waitUntil(5_000) { folders("Urlaub").singleOrNull()?.id == sync.get(note.id)!!.data.optString("folder") }
    }

    @Test
    fun withoutANameOrWithCancelNothingIsMade() {
        val note = note("Packliste"); val before = sync.all("folder").size
        val done = sheet(note)
        tap("Neuer Ordner …"); tap("Abbrechen")
        assertEquals(1, done())
        assertEquals(before, sync.all("folder").size)
        assertEquals(own, sync.get(note.id)!!.data.optString("folder"))
    }

    @Test
    fun anEmptyNameMakesNoFolder() {
        val note = note("Packliste"); val before = sync.all("folder").size
        val done = sheet(note)
        tap("Neuer Ordner …"); compose.onNode(hasSetTextAction()).performTextInput("  "); tap("Sichern")
        assertEquals(1, done())
        assertEquals(before, sync.all("folder").size)
    }

    @Test
    fun someoneElsesSharedNoteIsOfferedNoNewFolder() {
        folder("Urlaub")
        val mine = note("Packliste")
        sheet(SyncObject(mine.id, mine.kind, "share", sync.userId + 1, mine.data, mine.deleted, mine.version, mine.updated, mine.updatedBy))
        compose.onNodeWithText("Urlaub").assertIsDisplayed()
        compose.onNodeWithText("Neuer Ordner …").assertDoesNotExist()
    }
}

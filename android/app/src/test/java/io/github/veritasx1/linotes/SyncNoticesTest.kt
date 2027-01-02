package io.github.veritasx1.linotes

import android.view.View
import android.view.ViewGroup
import android.view.inspector.WindowInspector
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.StateFile
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.RichEditor
import io.github.veritasx1.linotes.ui.Route
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** What the person sees of cards a8302e6f, 8c843b1c and bb77f3d7 (pictures: -Pshots=<folder>). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class SyncNoticesTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val sync = SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) }
    private val state = AppState(sync).apply { signedIn = true }

    private fun note(vararg lines: String) = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", 1.0).put("modified", 1.0)
        .put("body", JSONArray(lines.map { JSONObject().put("t", "body").put("x", it) })))
    private fun lines(id: String) = sync.get(id)!!.data.getJSONArray("body").let { b -> (0 until b.length()).map { b.getJSONObject(it).getString("x") } }

    @Test
    fun refusedChangesAskBeforeTheyGo() {
        val note = note("Wanderkarte")
        @Suppress("UNCHECKED_CAST")
        val pending = SyncEngine::class.java.getDeclaredField("pending").apply { isAccessible = true }.get(sync) as ArrayList<JSONObject>
        pending.single { it.getString("id") == note.id }.put("rejected", "too-large")
        sync.rejectedCount.value = 1
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNodeWithText("Eine Änderung wurde nicht übertragen").assertExists()
        compose.onRoot().captureRoboImage("$out/abgelehnt_hinweis.png")
        compose.onNodeWithText("Ansehen").performClick()
        compose.waitForIdle()
        compose.onNode(isDialog()).captureRoboImage("$out/abgelehnt_liste.png")
        compose.onNodeWithText("Wanderkarte · Zu groß für den Server").performClick()
        compose.waitForIdle()
        assertEquals(1, sync.rejected().size)
        compose.onNode(isDialog()).captureRoboImage("$out/abgelehnt_verwerfen.png")
        compose.onNodeWithText("Verwerfen").performClick()
        compose.waitForIdle()
        assertEquals(0, sync.rejected().size)
        assertNull(sync.get(note.id))
        compose.onNodeWithText("Eine Änderung wurde nicht übertragen").assertDoesNotExist()
    }

    /** d3346941: whoever keeps writing while the storage is full must see it there, not only after going back. */
    @Test
    fun fullStorageIsSaidWhereSomebodyWrites() {
        val note = note("Titel", "eins")
        val list = sync.put("list", JSONObject().put("name", "Einkauf"))
        val full = "Der Speicher ist voll."
        sync.rejectedCount.value = 1
        compose.setContent { LiNotesApp(state) }
        for (route in listOf(Route.Editor(note.id), Route.ListDetail(list.id))) {
            compose.runOnIdle { state.push(route) }
            compose.waitForIdle()
            compose.onNode(hasText(full, substring = true)).assertDoesNotExist()
            compose.runOnIdle { sync.unsaved.value = true }
            compose.waitForIdle()
            compose.onNode(hasText(full, substring = true)).assertExists()
            compose.onNodeWithText("Ansehen").assertDoesNotExist()          // what was refused can wait
            compose.onRoot().captureRoboImage("$out/voll_${route::class.simpleName}.png")
            compose.runOnIdle { sync.unsaved.value = false }
            compose.waitForIdle()
            compose.onNode(hasText(full, substring = true)).assertDoesNotExist()
            compose.runOnIdle { state.pop() }
            compose.waitForIdle()
        }
    }

    /** The server does not know the account: a window once, then the line as long as it lasts. */
    @Test
    fun anUnknownAccountIsSaid() {
        val line = "Kein Abgleich: Der Server kennt deinen Account nicht."
        val window = "Der Server kennt deinen Account nicht"
        compose.setContent { LiNotesApp(state) }
        compose.onNodeWithText(line).assertDoesNotExist()
        compose.runOnIdle { sync.stranger.value = true }
        compose.waitForIdle()
        compose.onNodeWithText(window).assertExists()
        compose.onNode(hasText("LiNotes hat auf diesem Gerät nichts gelöscht.", substring = true)).assertExists()
        compose.onNode(isDialog()).captureRoboImage("$out/server_unbekannt_fenster.png")
        compose.onNodeWithText("OK").performClick()
        compose.waitForIdle()
        compose.onNodeWithText(window).assertDoesNotExist()
        compose.onRoot().captureRoboImage("$out/server_unbekannt.png")
        compose.onNodeWithText(line).performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Erneut versuchen").performClick()
        compose.waitForIdle()
        compose.onNodeWithText(window).assertDoesNotExist()
        compose.runOnIdle { sync.stranger.value = false }
        compose.waitForIdle()
        compose.onNodeWithText(line).assertDoesNotExist()
    }

    @Test
    fun damagedFileIsSaidOnce() {
        sync.damage.value = StateFile.Found.OLDER.name
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNode(hasText("vorige Fassung geöffnet", substring = true)).assertExists()
        compose.onNode(isDialog()).captureRoboImage("$out/datei_beschaedigt.png")
        compose.onNodeWithText("OK").performClick()
        compose.waitForIdle()
        assertNull(sync.damage.value)
    }

    private fun editor(view: View): RichEditor? = view as? RichEditor
        ?: (view as? ViewGroup)?.let { group -> (0 until group.childCount).firstNotNullOfOrNull { editor(group.getChildAt(it)) } }

    /** Somebody else changes the note while someone is typing in it: both stay, in the note and on the screen. */
    @Test
    fun typingIsNotOverwritten() {
        val note = note("Titel", "eins", "zwei")
        state.push(Route.Editor(note.id))
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        val editor = compose.runOnIdle { WindowInspector.getGlobalWindowViews().firstNotNullOf { editor(it) } }
        fun fromOutside(at: Int, text: String) = sync.update(note.id) { it.getJSONArray("body").getJSONObject(at).put("x", text) }

        compose.mainClock.autoAdvance = false
        compose.runOnUiThread { editor.text!!.append(" getippt"); fromOutside(1, "eins von Max") }
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(1000)
        compose.waitForIdle()
        assertEquals(listOf("Titel", "eins von Max", "zwei getippt"), lines(note.id))
        assertEquals("Titel\neins von Max\nzwei getippt", editor.text.toString().trim('\n'))
        assertEquals(1, sync.all("note").size)

        // The same line on both sides: theirs stays, what was typed lies beside it, and that is said.
        compose.mainClock.autoAdvance = false
        compose.runOnUiThread { editor.text!!.append(" und mehr"); fromOutside(2, "drei") }
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(1000)
        compose.waitForIdle()
        assertEquals("drei", lines(note.id)[2])
        val copy = sync.all("note").single { it.id != note.id }
        assertEquals(listOf("Titel (Konflikt)", "eins von Max", "zwei getippt und mehr"), lines(copy.id))
        assertTrue(editor.text.toString().contains("drei"))
        compose.onNode(hasText("Gleichzeitig geändert", substring = true)).assertExists()
        compose.onNode(isDialog()).captureRoboImage("$out/gleichzeitig.png")
    }
}

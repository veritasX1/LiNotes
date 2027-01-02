package io.github.veritasx1.linotes

import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.isDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.BoardsScreen
import io.github.veritasx1.linotes.ui.DeletionQuestion
import io.github.veritasx1.linotes.ui.LiNotesTheme
import io.github.veritasx1.linotes.ui.UndoBar
import io.github.veritasx1.linotes.ui.askClearDone
import io.github.veritasx1.linotes.ui.askDelete
import io.github.veritasx1.linotes.ui.askFirst
import io.github.veritasx1.linotes.ui.deleteItem
import io.github.veritasx1.linotes.ui.deleteMessage
import io.github.veritasx1.linotes.ui.deleteTitle
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Card bdbca841: nothing with contents goes without a question, and the question says what goes. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class DeleteAskedTest {
    @get:Rule val compose = createComposeRule()
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }
    private val state by lazy { AppState(sync).apply { signedIn = true } }

    private fun put(kind: String, vararg values: Pair<String, Any>) = sync.put(kind, JSONObject().apply { values.forEach { (k, v) -> put(k, v) } })
    private fun board(cards: Int): SyncObject {
        val board = put("board", "name" to "Umzug"); val column = put("column", "board" to board.id, "name" to "Offen")
        repeat(cards) { put("card", "board" to board.id, "column" to column.id, "title" to "Kiste $it") }
        return board
    }
    private fun shared(obj: SyncObject) = SyncObject(obj.id, obj.kind, "s1", obj.owner, obj.data, false, 1, 0.0, 1)
    private fun question() = compose.setContent { val r by sync.revision.collectAsState(); r.let { LiNotesTheme { DeletionQuestion(state); UndoBar(state) } } }
    private fun tap(text: String) { compose.onNodeWithText(text).performClick(); compose.waitForIdle() }

    @Test fun fromTheMenuOfABoard() {
        val board = board(2); val other = board(1)
        sync.update(other.id) { it.put("name", "Garten") }
        compose.setContent { val r by sync.revision.collectAsState(); LiNotesTheme { BoardsScreen(state, r); DeletionQuestion(state) } }
        fun ask() {
            compose.onNodeWithText("Umzug").performTouchInput { longClick() }; compose.waitForIdle()
            tap("Board löschen …")
            compose.onNodeWithText("Board „Umzug“ löschen?").assertIsDisplayed()
            compose.onNodeWithText("Das Board und seine 2 Karten werden endgültig gelöscht.").assertIsDisplayed()
        }
        ask(); tap("Abbrechen")
        assertNotNull(sync.get(board.id)); assertEquals(3, sync.all("card").size); assertNull(state.deletion)
        ask(); tap("Löschen")
        assertNull(sync.get(board.id)); assertEquals(listOf(other.id), sync.all("card").map { it.data.optString("board") })
        assertEquals(1, sync.all("column").count { it.data.optString("board") == other.id })
    }

    /** What comes in while the question stands is counted and deleted too. */
    @Test fun countedAnew() {
        val board = board(1); question()
        compose.runOnIdle { state.askDelete(board) }; compose.waitForIdle()
        compose.onNodeWithText("Das Board und seine Karte werden endgültig gelöscht.").assertIsDisplayed()
        put("card", "board" to board.id, "column" to "weg", "title" to "Nachzügler"); compose.waitForIdle()
        // The window of the question grows with its words, that takes a moment more.
        compose.waitUntil(5_000) { compose.onNodeWithText("Das Board und seine 2 Karten werden endgültig gelöscht.").isDisplayed() }
        tap("Löschen"); assertTrue(sync.all("card").isEmpty())
    }

    @Test fun eachKindSaysWhatGoes() {
        val empty = board(0)
        assertEquals("Das Board wird endgültig gelöscht.", deleteMessage(sync, empty))
        assertEquals("Geteiltes Board „Umzug“ löschen?", deleteTitle(sync, shared(empty)))
        assertEquals("Das Board wird endgültig gelöscht, auch bei allen, mit denen es geteilt ist.", deleteMessage(sync, shared(empty)))
        val column = put("column", "name" to "Offen"); val card = put("card", "column" to column.id, "title" to "Kiste", "evidence" to JSONArray().put(JSONObject()).put(JSONObject()))
        assertEquals("Die Spalte und ihre Karte werden endgültig gelöscht.", deleteMessage(sync, column))
        assertEquals("Karte „Kiste“ löschen?", deleteTitle(sync, card))
        assertEquals("Die Karte und ihre 2 Nachweise werden endgültig gelöscht.", deleteMessage(sync, card))
        val list = put("list", "name" to "Einkauf"); put("item", "list" to list.id, "text" to "Milch")
        assertEquals("Die Liste und ihr Eintrag werden endgültig gelöscht.", deleteMessage(sync, list))
        assertEquals("Der Plan wird endgültig gelöscht.", deleteMessage(sync, put("plan", "name" to "Schicht")))
        val long = deleteTitle(sync, put("plan", "name" to "x".repeat(300))); assertTrue(long, long.length < 90 && long.endsWith("…“ löschen?"))
    }

    /** Notes go to „Zuletzt gelöscht“, lists, boards and plans stay – plans too, they vanished from sight before. */
    @Test fun aFolder() {
        val folder = put("folder", "name" to "Reise"); val sub = put("folder", "name" to "Rom", "parent" to folder.id)
        assertEquals("Ordner „Reise“ und seine Unterordner löschen?", deleteTitle(sync, folder))
        val note = put("note", "folder" to sub.id, "body" to JSONArray()); val kept = listOf("list", "board", "plan").map { put(it, "folder" to sub.id, "name" to it) }
        assertEquals("Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.", deleteMessage(sync, folder))
        // Shared: gone for everybody, and the same about what stays.
        assertEquals("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
            io.github.veritasx1.linotes.ui.folderMessage(sync, folder, true))
        assertEquals("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
            io.github.veritasx1.linotes.ui.folderMessage(sync, put("folder", "name" to "Nur Listen").also { f -> put("list", "folder" to f.id, "name" to "Packen") }, true))
        question(); compose.runOnIdle { state.askDelete(folder) }; compose.waitForIdle(); tap("Löschen")
        assertNull(sync.get(folder.id)); assertNull(sync.get(sub.id)); assertTrue(sync.get(note.id)!!.data.has("trashed"))
        kept.forEach { assertFalse(it.kind, sync.get(it.id)!!.data.has("folder")) }
        assertEquals("Der Ordner ist leer.", deleteMessage(sync, put("folder", "name" to "Leer")))
    }

    /** 7ff133c8: a changed entry is kept when the list is left without „Fertig“; emptied and left, it stays as it was. */
    @Test fun aChangedEntryIsKept() {
        val list = put("list", "name" to "Einkauf"); val milk = put("item", "list" to list.id, "text" to "Milch", "order" to 1)
        var open by androidx.compose.runtime.mutableStateOf(true)
        compose.setContent { val r by sync.revision.collectAsState(); LiNotesTheme { if (open) io.github.veritasx1.linotes.ui.ListDetailScreen(state, list.id, r) } }
        fun leaveWith(before: String, text: String) {
            tap(before); compose.onNode(androidx.compose.ui.test.hasSetTextAction() and androidx.compose.ui.test.hasText(before)).performTextReplacement(text); compose.waitForIdle()
            open = false; compose.waitForIdle()
        }
        leaveWith("Milch", "2 Milch"); assertEquals("2 Milch", sync.get(milk.id)!!.data.getString("text"))
        open = true; compose.waitForIdle()
        leaveWith("2 Milch", ""); assertEquals("2 Milch", sync.get(milk.id)!!.data.getString("text"))
    }

    /** b12a85f8: S1 is only a question, „Verschieben“ is its button. */
    @Test fun theQuestionBeforeSomeoneLosesIt() {
        var moved = 0; question()
        compose.runOnIdle { state.askFirst("Rezept", "Frage", "Verschieben") { moved++ } }; compose.waitForIdle(); tap("Abbrechen"); assertEquals(0, moved)
        compose.runOnIdle { state.askFirst("Rezept", "Frage", "Verschieben") { moved++ } }; compose.waitForIdle(); tap("Verschieben"); assertEquals(1, moved); assertNull(state.deletion)
    }

    @Test fun entriesOfAList() {
        val list = put("list", "name" to "Einkauf")
        val milk = put("item", "list" to list.id, "text" to "Milch", "done" to true, "order" to 3.5); val bread = put("item", "list" to list.id, "text" to "Brot", "done" to false)
        question()
        compose.runOnIdle { state.deleteItem(milk) }; compose.waitForIdle()
        assertNull(sync.get(milk.id)); compose.onNodeWithText("„Milch“ gelöscht").assertIsDisplayed()
        tap("Rückgängig")
        val back = sync.all("item").single { it.data.optString("text") == "Milch" }
        assertEquals(milk.data.toString(), back.data.toString()); assertNull(state.undo)
        compose.runOnIdle { state.askClearDone(list) }; compose.waitForIdle()
        compose.onNodeWithText("Erledigte in „Einkauf“ löschen?").assertIsDisplayed(); tap("Abbrechen"); assertEquals(2, sync.all("item").size)
        compose.runOnIdle { state.askClearDone(list) }; compose.waitForIdle(); tap("Löschen")
        assertEquals(listOf(bread.id), sync.all("item").map { it.id })
    }

    /** No screen deletes by itself. Left: an empty new note, and a note after its own question (EraseQuestion). */
    @Test fun onlyInOnePlace() {
        val files = File("src/main/java/io/github/veritasx1/linotes").walk().filter { it.extension == "kt" && it.parentFile?.name == "ui" }.toList()
        assertTrue(files.size > 15)
        val found = files.filter { it.name != "Deleting.kt" }.flatMap { f -> f.readLines().filter { Regex("""\bsync\.delete\(""").containsMatchIn(it) }.map { f.name + ": " + it.trim() } }
        assertEquals(listOf("EditorScreen.kt: sync.delete(noteId)", "NotesScreens.kt: state.sync.delete(note.id)"), found.sorted())
    }
}

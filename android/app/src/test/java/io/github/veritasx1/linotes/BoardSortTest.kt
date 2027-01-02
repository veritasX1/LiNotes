package io.github.veritasx1.linotes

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
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.Route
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

/** 2df5d14f: a board shows its cards by priority or by due date, their own order stays. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class BoardSortTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }

    private fun cards(): Pair<String, String> {
        val board = sync.put("board", JSONObject().put("name", "Haushalt")).id
        val column = sync.put("column", JSONObject().put("board", board).put("name", "Offen").put("order", 0)).id
        listOf(Triple("Fenster putzen", "", "2027-02-01"), Triple("Steuer", "mittel", ""), Triple("Heizung melden", "hoch", ""),
            Triple("Regal", "niedrig", "2027-01-05"), Triple("Arzt anrufen", "hoch", "2027-01-04"), Triple("Komisch", "xyz", "bald"))
            .forEachIndexed { order, (title, priority, due) ->
                sync.put("card", JSONObject().put("board", board).put("column", column).put("title", title).put("order", order).apply {
                    if (priority.isNotEmpty()) put("priority", priority)
                    if (due.isNotEmpty()) put("due", due)
                })
            }
        return board to column
    }

    private fun titles(sort: String) = Model.sortCards(sync.all("card").filter { it.data.has("order") }.shuffled(), sort).map { it.data.getString("title") }

    @Test
    fun theRules() {
        cards()
        val own = listOf("Fenster putzen", "Steuer", "Heizung melden", "Regal", "Arzt anrufen", "Komisch")
        assertEquals(own, titles(""))
        assertEquals(listOf("Heizung melden", "Arzt anrufen", "Steuer", "Regal", "Fenster putzen", "Komisch"), titles("priority"))
        assertEquals(listOf("Arzt anrufen", "Regal", "Fenster putzen", "Steuer", "Heizung melden", "Komisch"), titles("due"))
        assertEquals("a sort from later: their own order", own, titles("spaeter"))
    }

    @Test
    fun chosenOnTheBoard() {
        val (board) = cards()
        val before = sync.all("card").associate { it.id to it.data.toString() }
        val state = AppState(sync).apply { signedIn = true; push(Route.Board(board)) }
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Ansicht und Sortierung").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Nach Priorität sortieren").performClick()
        compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/board_sortieren.png")
        assertEquals("priority", sync.get(board)!!.data.getString("sort"))
        fun top(title: String) = compose.onNodeWithText(title, substring = true).fetchSemanticsNode().boundsInRoot.top
        assertTrue(top("Heizung melden") < top("Fenster putzen"))
        assertEquals("the cards themselves stay as they are", before, sync.all("card").associate { it.id to it.data.toString() })
        compose.onNodeWithContentDescription("Ansicht und Sortierung").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Eigene Reihenfolge").performClick()
        compose.waitForIdle()
        assertFalse(sync.get(board)!!.data.has("sort"))
        assertTrue(top("Fenster putzen") < top("Heizung melden"))
    }
}

package io.github.veritasx1.linotes

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.click
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesTheme
import io.github.veritasx1.linotes.ui.ListDetailScreen
import io.github.veritasx1.linotes.ui.NoteListScreen
import io.github.veritasx1.linotes.ui.Route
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
import org.robolectric.annotation.GraphicsMode

/** Card 3950bd32: a swipe to the left shows buttons and deletes nothing by itself, in the notes, in „Zuletzt gelöscht“ and in lists. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class SwipeTest {
    @get:Rule val compose = createComposeRule()
    private val sync by lazy { SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) } }
    private val state by lazy { AppState(sync).apply { signedIn = true } }

    private fun note(title: String, trashed: Boolean = false) = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId))
        .put("created", Model.now()).put("modified", Model.now()).apply { if (trashed) put("trashed", Model.now()) }
        .put("body", JSONArray().put(JSONObject().put("t", "title").put("x", title)).put(JSONObject().put("t", "body").put("x", "Text")))).id

    private fun notes(key: String, scale: Float = 1f) = compose.setContent {
        val revision by sync.revision.collectAsState()
        CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, scale)) { LiNotesTheme { NoteListScreen(state, key, revision) } }
    }

    private fun swipe(text: String, by: Int) {
        compose.onNodeWithText(text, useUnmergedTree = true).performTouchInput {
            down(center); repeat(10) { moveBy(Offset(by.dp.toPx() / 10, 0f), 40) }; advanceEventTime(300); up()
        }
        compose.waitForIdle()
    }
    private fun trashed(id: String) = sync.get(id)!!.data.has("trashed")
    private fun tap(text: String) { compose.onNodeWithText(text).performClick(); compose.waitForIdle() }
    private fun gone(text: String) = compose.onNodeWithText(text).assertDoesNotExist()

    @Test
    fun theSwipeOnlyShowsTheButtons() {
        val id = note("Packliste")
        notes("all")
        swipe("Packliste", -330)          // as far as it goes
        assertFalse(trashed(id))
        compose.onNodeWithText("Verschieben").assertIsDisplayed()
        System.getProperty("linotes.shots")?.let { compose.onRoot().captureRoboImage("$it/wischen.png") }
        tap("Löschen")
        assertTrue(trashed(id))
    }

    @Test
    fun movingAsksWhere() {
        val id = note("Packliste")
        val trip = sync.put("folder", JSONObject().put("name", "Urlaub")).id
        notes("all")
        swipe("Packliste", -200)
        tap("Verschieben")
        compose.onNodeWithText("Verschieben nach").assertIsDisplayed()
        tap("Urlaub")
        compose.waitUntil(5_000) { sync.get(id)!!.data.optString("folder") == trip }
        assertFalse(trashed(id))
    }

    /** A tap on the open row closes it and does not open the note; a short pull opens nothing. */
    @Test
    fun tapCloses() {
        note("Packliste")
        notes("all")
        swipe("Packliste", -40); gone("Löschen")
        swipe("Packliste", -200)
        compose.onNodeWithText("Löschen").assertIsDisplayed()
        compose.onRoot().performTouchInput { click(Offset(60.dp.toPx(), rowMiddle())) }; compose.waitForIdle()
        gone("Löschen")
        assertEquals(0, state.stack.count { it is Route.Editor })
        tap("Packliste")
        assertEquals(1, state.stack.count { it is Route.Editor })
    }
    private fun rowMiddle() = compose.onNodeWithText("Packliste", useUnmergedTree = true).fetchSemanticsNode().let { it.positionInRoot.y + it.size.height / 2 }      // pulled out of sight its visible bounds are empty

    /** One row at a time, and the button belongs to the row that is open. */
    @Test
    fun onlyOneIsOpen() {
        val first = note("Packliste")
        val second = note("Bahnhof")
        notes("all")
        swipe("Packliste", -200); swipe("Bahnhof", -200)
        compose.onNodeWithText("Löschen").assertIsDisplayed()          // fails if there were two
        tap("Löschen")
        assertTrue(trashed(second)); assertFalse(trashed(first))
        gone("Löschen")
    }

    @Test
    fun rightPins() {
        val id = note("Packliste")
        notes("all")
        swipe("Packliste", 150); assertTrue(sync.get(id)!!.data.optBoolean("pinned"))
        swipe("Packliste", 150); assertFalse(sync.get(id)!!.data.optBoolean("pinned"))
    }

    /** In „Zuletzt gelöscht“ nothing goes for good without an answer. */
    @Test
    fun forGoodOnlyAfterTheQuestion() {
        val id = note("Packliste", trashed = true)
        notes("trash")
        swipe("Packliste", 150); assertFalse(sync.get(id)!!.data.optBoolean("pinned"))
        swipe("Packliste", -330)
        gone("Verschieben")
        tap("Löschen")
        compose.onNodeWithText("Endgültig löschen?").assertIsDisplayed()
        assertNotNull(sync.get(id))
        tap("Abbrechen")
        assertNotNull(sync.get(id)); gone("Endgültig löschen?")
        swipe("Packliste", -200); tap("Löschen")
        tap("Löschen")          // in the question; the button behind the row is gone
        assertNull(sync.get(id))
    }

    @Test
    fun entriesOfAList() {
        val list = Model.defaultList(sync.userId)
        fun entry(text: String) = sync.put("item", JSONObject().put("list", list).put("text", text).put("by", sync.userId)).id
        val milk = entry("Milch"); val bread = entry("Brot")
        compose.setContent { val revision by sync.revision.collectAsState(); LiNotesTheme { ListDetailScreen(state, list, revision) } }
        swipe("Milch", -330)
        assertNotNull(sync.get(milk))
        tap("Löschen")
        assertNull(sync.get(milk)); assertNotNull(sync.get(bread))
        gone("Löschen")
    }

    /** At 200 % both words stand in full on their buttons. */
    @Test
    fun largeText() {
        note("Packliste")
        notes("all", 2f)
        swipe("Packliste", -380)
        val row = compose.onRoot().getUnclippedBoundsInRoot()
        for (word in listOf("Verschieben", "Löschen")) {
            val node = compose.onNodeWithText(word).assertIsDisplayed()
            val place = node.getUnclippedBoundsInRoot()
            assertTrue("$word $place", place.left >= row.left && place.right <= row.right)
            val laid = mutableListOf<TextLayoutResult>()
            compose.onNode(SemanticsMatcher("text $word") { n -> n.config.getOrNull(SemanticsProperties.Text)?.any { it.text == word } == true }, useUnmergedTree = true)
                .fetchSemanticsNode().config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(laid)
            assertTrue(word, laid.isNotEmpty() && laid.none { it.cut() })
        }
        System.getProperty("linotes.shots")?.let { compose.onRoot().captureRoboImage("$it/wischen-gross.png") }
    }

    /** Those who cannot swipe find the same actions on the row. */
    @Test
    fun actionsWithoutSwiping() {
        val id = note("Packliste")
        notes("all")
        val actions = compose.onNode(SemanticsMatcher.keyIsDefined(SemanticsActions.CustomActions)).fetchSemanticsNode().config[SemanticsActions.CustomActions]
        assertEquals(listOf("Anheften", "Verschieben", "Löschen"), actions.map { it.label })
        compose.runOnIdle { actions.last().action() }
        assertTrue(trashed(id))
    }
}

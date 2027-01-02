package io.github.veritasx1.linotes

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Marks
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.Route
import io.github.veritasx1.linotes.ui.marksSeen
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Bookmarks (8e7f3e21): notes, headings, searches. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class MarksTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"
    private val shared = JSONObject(File(System.getProperty("linotes.repo")!!, "shared/lesezeichen/faelle.json").readText())
    private fun marks(list: JSONArray) = List(list.length()) { list.getJSONObject(it) }
    private fun plain(marks: List<JSONObject>) = marks.map { m -> listOf("k", "n", "x", "q", "in").joinToString("|") { m.optString(it) } }

    @Test
    fun theSharedCases() {
        val notes = shared.getJSONObject("notizen")
        val usable = { mark: JSONObject -> Marks.usable(mark) { notes.optJSONObject(it) } }
        val cases = shared.getJSONArray("faelle")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i); val before = marks(case.getJSONArray("vorher")); val mark = case.getJSONObject("was")
            val after = when (case.getString("tun")) {
                "toggle" -> Marks.toggle(before, mark)
                "auf" -> Marks.move(before, mark, -1, usable)
                "ab" -> Marks.move(before, mark, 1, usable)
                "sperren" -> Marks.locked(before, mark.getString("n"))
                "geloescht" -> Marks.deleted(before, mark.getString("n"))
                else -> error(case)
            }
            assertEquals(case.getString("name"), plain(marks(case.getJSONArray("nachher"))), plain(after))
        }
        val seen = shared.getJSONObject("sichtbar"); val all = marks(seen.getJSONArray("marks"))
        assertEquals(seen.getJSONArray("davon").toString(), JSONArray(all.indices.filter { usable(all[it]) }).toString())
    }

    private lateinit var sync: SyncEngine
    private lateinit var trip: String
    private fun state(): AppState {
        sync = SyncEngine(ApplicationProvider.getApplicationContext()); sync.startLocal("Erika"); Model.ensureDefaults(sync)
        fun note(vararg blocks: Pair<String, String>) = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", Model.now()).put("modified", Model.now())
            .put("body", JSONArray(blocks.map { JSONObject().put("t", it.first).put("x", it.second) }))).id
        trip = note("title" to "Fahrradtour", *(1..30).map { "body" to "Zeile $it" }.toTypedArray(), "heading" to "Packliste", "body" to "Flickzeug", *(1..30).map { "body" to "Ende $it" }.toTypedArray())
        note("title" to "Bahnhof", "body" to "Der Zug fährt um neun.")
        sync.changeMarks { listOf(Marks.note(trip), Marks.heading(trip, "Packliste"), Marks.search("Zug", "all")) }
        return AppState(sync).apply { signedIn = true }
    }

    @Test
    fun trashAndBack() {
        state()
        assertEquals(3, marksSeen(sync).size)
        sync.update(trip) { it.put("trashed", Model.now()) }; assertEquals(1, marksSeen(sync).size)
        sync.update(trip) { it.remove("trashed") }; assertEquals(3, marksSeen(sync).size)
        sync.proFeatures = true; assertEquals("other settings leave them alone", 3, sync.marks().size)
        sync.changeMarks { emptyList() }; assertEquals(0, sync.marks().size); assertEquals(true, sync.proFeatures)
    }

    @Test
    fun deletedForGood() {
        state(); sync.delete(trip)
        assertEquals("the text of its heading goes as well", listOf("search"), sync.marks().map { it.getString("k") })
    }

    /** A link in a note opens at once, with nothing else tapped before. */
    @Test
    fun aLinkInTheNoteIsWired() {
        val state = state(); val opened = mutableListOf<String>(); state.launchLink = { opened += it }; lateinit var here: android.view.View
        compose.setContent { here = androidx.compose.ui.platform.LocalView.current; LiNotesApp(state) }; compose.runOnIdle { state.push(Route.Editor(trip)) }; compose.waitForIdle()
        fun all(view: android.view.View): List<android.view.View> = listOf(view) + ((view as? android.view.ViewGroup)?.let { g -> (0 until g.childCount).flatMap { all(g.getChildAt(it)) } } ?: emptyList())
        compose.runOnIdle { all(here.rootView).filterIsInstance<io.github.veritasx1.linotes.ui.RichEditor>().single().onOpenLink!!("https://example.org") }
        assertEquals(listOf("https://example.org"), opened)
    }

    @Test
    fun opensWhatWasMarked() {
        val state = state(); val overview = state.route
        compose.setContent { LiNotesApp(state) }; compose.waitForIdle()
        compose.onNodeWithText("Packliste").performClick(); compose.waitForIdle()
        assertEquals(Route.Editor(trip, "Packliste"), state.route)
        compose.onRoot().captureRoboImage("$out/lesezeichen_sprung.png")
        state.pop(); compose.waitForIdle(); assertEquals(overview, state.route)
        compose.onNodeWithText("Zug").performClick(); compose.waitForIdle()
        assertEquals(Route.NoteList("all", "Zug"), state.route)
        compose.onNodeWithText("Bahnhof").assertIsDisplayed(); compose.onNodeWithText("Fahrradtour").assertDoesNotExist()
        compose.onRoot().captureRoboImage("$out/lesezeichen_suche.png")
        compose.onNodeWithText("Lesezeichen für diese Suche entfernen").performClick(); compose.waitForIdle()
        assertEquals(2, sync.marks().size); compose.onNodeWithText("Suche als Lesezeichen merken").assertExists()
    }

    private fun shot(name: String) {
        val state = state(); compose.setContent { LiNotesApp(state) }; compose.waitForIdle(); compose.onRoot().captureRoboImage("$out/$name.png")
    }
    @Test fun light() = shot("lesezeichen_hell")
    @Test fun dark() { RuntimeEnvironment.setQualifiers("+night"); shot("lesezeichen_dunkel") }
    @Test fun large() {
        RuntimeEnvironment.setFontScale(2f); shot("lesezeichen_200")
        // 1099bee8: the date left "Heute" no room but for three dots; a short number stays beside its name.
        fun place(text: String) = compose.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
        val today = place("Heute"); val date = place(io.github.veritasx1.linotes.data.Dates.withWeekday(java.time.LocalDate.now()))
        assertTrue("$today $date", date.top >= today.bottom && date.left == today.left)
    }
}

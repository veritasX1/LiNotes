package io.github.veritasx1.linotes

import android.content.Intent
import android.os.Bundle
import android.os.Parcel
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.filterToOne
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.text.AnnotatedString
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.Plans
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.Route
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Card 9250058b: what was typed is still there when the window is made anew (turning, dark mode) and when Android ended the app
 *  in the background. The second is a new AppState that only gets the saved Bundle; that the notes themselves survive is in
 *  StateFileTest. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class DraftsTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app: LiNotesApplication = ApplicationProvider.getApplicationContext()
    private val sync get() = app.state.sync
    private lateinit var window: ActivityController<MainActivity>

    @Before fun start() {
        sync.startLocal("Erika"); Model.ensureDefaults(sync)
        app.state.signedIn = true
        sync.put("board", JSONObject().put("name", "Umzug"), id = "b")
        sync.put("column", JSONObject().put("board", "b").put("name", "Offen").put("order", 0), id = "s")
        sync.put("card", JSONObject().put("board", "b").put("column", "s").put("title", "Kisten packen").put("notes", ""), id = "k")
        sync.put("list", JSONObject().put("name", "Einkauf"), id = "l")
        sync.put("item", JSONObject().put("list", "l").put("text", "Milch"), id = "i")
    }

    @After fun end() { runCatching { window.pause().stop().destroy() } }

    private fun open(tab: Int, vararg routes: Route) {
        app.state.tab = tab
        routes.forEach { app.state.push(it) }
        window = Robolectric.buildActivity(MainActivity::class.java).setup()
        compose.waitForIdle()
    }

    private fun saved() = Bundle().also { window.pause().stop().saveInstanceState(it) }

    private fun again(ended: Boolean) {
        if (!ended) window.recreate()
        else {
            val parcel = Parcel.obtain().apply { writeBundle(saved()); setDataPosition(0) }
            window.destroy()
            LiNotesApplication::class.java.getDeclaredField("state").apply { isAccessible = true }.set(app, AppState(sync).apply { signedIn = true })
            window = Robolectric.buildActivity(MainActivity::class.java).setup(parcel.readBundle(javaClass.classLoader))
        }
        compose.waitForIdle()
    }

    /** Into the field that shows [now] (or stands beside the placeholder), without the focus and its blinking cursor. */
    private fun type(now: String, text: String) {
        val field = SemanticsMatcher("field with „$now“") { it.config.getOrNull(SemanticsProperties.EditableText)?.text == now }
        val above = hasSetTextAction() and hasAnyAncestor(isDialog())         // an open window covers the fields behind it
        val open = compose.onAllNodes(above).fetchSemanticsNodes().isNotEmpty()
        compose.onAllNodes(if (open) above else hasSetTextAction()).filterToOne(field).performSemanticsAction(SemanticsActions.SetText) { it(AnnotatedString(text)) }
        compose.waitForIdle()
    }

    private fun shows(text: String) = compose.onAllNodes(hasText(text)).fetchSemanticsNodes().isNotEmpty()

    private fun both(check: (Boolean) -> Unit) = listOf(false, true).forEach(check)

    @Test fun card() = both { ended ->
        open(2, Route.Board("b"))
        compose.onNodeWithText("Kisten packen").performClick()
        compose.waitForIdle()
        type("", "Keller zuerst $ended")
        sync.update("k") { it.put("color", "blau") }          // someone else, another field
        again(ended)
        assertTrue("open again with the text", shows("Keller zuerst $ended") && shows("Fertig"))
        assertEquals("Keller zuerst $ended", sync.get("k")!!.data.getString("notes"))
        assertEquals("blau", sync.get("k")!!.data.getString("color"))
        type("Keller zuerst $ended", "Keller zuletzt")
        compose.onNodeWithText("Fertig").performClick()
        compose.waitForIdle()
        assertEquals("Keller zuletzt", sync.get("k")!!.data.getString("notes"))
        assertEquals(1, sync.all("card").size)
        sync.update("k") { it.put("notes", "") }
        end(); app.state.signOutOfView()
    }

    @Test fun newCard() = both { ended ->
        open(2, Route.Board("b"))
        type("", "Lampen $ended")
        again(ended)
        assertTrue(shows("Lampen $ended"))
        assertEquals("nothing made of it yet", 1, sync.all("card").size)
        end(); app.state.signOutOfView()
    }

    @Test fun listEntries() = both { ended ->
        open(1, Route.ListDetail("l"))
        type("", "Brot")
        again(ended)
        assertTrue(shows("Brot"))
        assertEquals(1, sync.all("item").size)
        end(); app.state.signOutOfView()
    }

    @Test fun changedListEntry() = both { ended ->
        open(1, Route.ListDetail("l"))
        compose.onNodeWithText("Milch").performClick()
        compose.waitForIdle()
        type("Milch", "Hafermilch")
        again(ended)
        assertTrue(shows("Hafermilch"))
        // Leaving the field in any way keeps it (7ff133c8), it does not need „Fertig“.
        assertEquals("Hafermilch", sync.get("i")!!.data.getString("text"))
        sync.update("i") { it.put("text", "Milch") }          // for the second round
        end(); app.state.signOutOfView()
    }

    @Test fun planTaskCountsOnlyWhenSaved() = both { ended ->
        val plan = Plans.template("projektplan").put("name", "Umzug")
        val first = Plans.tasks(plan).first().getString("x")
        sync.put("plan", plan, id = "p")
        open(3, Route.Plan("p"))
        compose.onAllNodesWithText(first).onFirst().performClick()
        compose.waitForIdle()
        type(first, "Wagen mieten")
        again(ended)
        assertTrue(shows("Wagen mieten"))
        compose.onNodeWithText("Abbrechen").performClick()
        compose.waitForIdle()
        assertFalse(shows("Wagen mieten"))
        assertEquals(first, Plans.tasks(sync.get("p")!!.data).first().getString("x"))
        end(); app.state.signOutOfView()
    }

    @Test fun planCell() = both { ended ->
        sync.put("plan", Plans.setCell(Plans.setRow(Plans.template("leer").put("name", "Putzen"), 0, "Küche"), 0, 0, "Max", "blue"), id = "p")
        open(3, Route.Plan("p"))
        compose.onNodeWithText("Max").performClick()
        compose.waitForIdle()
        type("Max", "Erika")
        again(ended)
        assertTrue(shows("Erika"))
        assertEquals("Max", Plans.cells(sync.get("p")!!.data)[0][0]!!.getString("x"))
        // The row is gone when the app comes back: its window stays closed.
        sync.put("plan", Plans.removeRow(sync.get("p")!!.data, 0), id = "p")
        again(ended)
        end(); app.state.signOutOfView()
    }

    /** A password is not in what Android gets to keep; a name is, so the search finds what is there. */
    @Test fun noPasswordIsHandedOver() {
        fun given(text: String): Boolean {
            val parcel = Parcel.obtain().apply { writeBundle(saved()) }
            val all = String(parcel.marshall(), Charsets.ISO_8859_1)
            window.start().resume()
            return listOf(Charsets.UTF_16LE, Charsets.UTF_8).any { String(text.toByteArray(it), Charsets.ISO_8859_1) in all }
        }
        app.state.createVault("Mondschein", "")
        open(0, Route.Settings)
        compose.onNode(androidx.compose.ui.test.hasScrollToIndexAction()).performScrollToNode(hasText("Notizen-Passwort ändern …"))
        compose.onNodeWithText("Notizen-Passwort ändern …").performClick()
        compose.waitForIdle()
        val first = compose.onAllNodes(hasSetTextAction() and hasAnyAncestor(isDialog())).onFirst()
        first.performSemanticsAction(SemanticsActions.SetText) { it(AnnotatedString("Mondschein")) }
        compose.waitForIdle()
        assertFalse(given("Mondschein"))
        compose.onNodeWithText("Abbrechen").performClick()
        app.state.signOutOfView(); app.state.tab = 1
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Neue Liste")).performClick()
        compose.waitForIdle()
        type("", "Drogerie")
        assertTrue(given("Drogerie"))
    }

    /** f70ba693: a slip in the new notes password would lock the notes for ever. It is typed twice, and the window stays with everything in it. */
    @Test fun newNotesPasswordIsTypedTwice() {
        fun opens(password: String) = runCatching { io.github.veritasx1.linotes.data.Vault.unlock(app.state.vaultObject()!!.data, password) }.isSuccess
        app.state.createVault("Mondschein", "")
        open(0, Route.Settings)
        compose.onNode(androidx.compose.ui.test.hasScrollToIndexAction()).performScrollToNode(hasText("Notizen-Passwort ändern …"))
        compose.onNodeWithText("Notizen-Passwort ändern …").performClick(); compose.waitForIdle()
        fun fill(vararg values: String) {
            values.forEachIndexed { i, value -> compose.onAllNodes(hasSetTextAction() and hasAnyAncestor(isDialog()))[i].performSemanticsAction(SemanticsActions.SetText) { it(AnnotatedString(value)) } }
            compose.waitForIdle(); compose.onNodeWithText("Ändern").performClick(); compose.waitForIdle()
        }
        for ((new, again, said) in listOf(Triple("", "", "Das Passwort muss mindestens 6 Zeichen haben."), Triple("kurz", "kurz", "Das Passwort muss mindestens 6 Zeichen haben."),
            Triple("Sonnenschein", "Sonnenschien", "Die Passwörter stimmen nicht überein."))) {
            fill("Mondschein", new, again); compose.onNodeWithText(said).assertExists(); assertTrue(opens("Mondschein"))
        }
        fill("Mondschien", "Sonnenschein", "Sonnenschein")
        compose.waitUntil(20_000) { compose.onAllNodesWithText("Das aktuelle Passwort ist falsch.").fetchSemanticsNodes().isNotEmpty() }
        fill("Mondschein", "Sonnenschein", "Sonnenschein")
        compose.waitUntil(20_000) { compose.onAllNodes(isDialog()).fetchSemanticsNodes().isEmpty() }
        assertTrue(opens("Sonnenschein")); assertFalse(opens("Mondschein"))
        for (short in listOf("", "kurz")) assertTrue(runCatching { app.state.changeVaultPassword("Sonnenschein", short, "") }.isFailure); assertTrue(opens("Sonnenschein"))
    }

    /** 2ab6d7bd: a locked note is open here and somebody writes, while another device changes it and the notes password. Both texts stay. */
    @Test fun passwordChangedElsewhereWhileWriting() {
        fun words(vararg lines: String) = JSONArray(lines.map { JSONObject().put("t", "p").put("x", it) })
        app.state.createVault("altes Passwort", "")
        val note = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("title", "Eins").put("enc", io.github.veritasx1.linotes.data.Vault.sealBody(app.state.vaultKey!!, words("Eins"))))
        open(0, Route.Editor(note.id))
        fun editor(view: android.view.View): io.github.veritasx1.linotes.ui.RichEditor? = view as? io.github.veritasx1.linotes.ui.RichEditor
            ?: (view as? android.view.ViewGroup)?.let { group -> (0 until group.childCount).firstNotNullOfOrNull { editor(group.getChildAt(it)) } }
        val (vault, key) = io.github.veritasx1.linotes.data.Vault.create("neues Passwort", "")
        compose.runOnIdle {
            editor(window.get().window.decorView)!!.text!!.append("\nZeile von B")
            sync.put("vault", vault, null, "vault-${sync.userId}")
            sync.update(note.id) { it.put("enc", io.github.veritasx1.linotes.data.Vault.sealBody(key, words("Eins", "Zeile von A"))) }
        }
        compose.waitForIdle()
        assertEquals(null, app.state.vaultKey)
        app.state.unlock("neues Passwort")
        val found = sync.all("note").filter { Model.isLocked(it) }.map { n -> io.github.veritasx1.linotes.data.Vault.openBody(key, n.data.getJSONObject("enc")).let { b -> (0 until b.length()).map { b.getJSONObject(it).optString("x") } } }
        assertEquals("$found", 2, found.size)
        assertTrue("$found", found.any { "Zeile von A" in it } && found.any { "Zeile von B" in it })
        app.state.lockAll(); app.state.signOutOfView()
    }

    @Test fun nameOfANewList() = both { ended ->
        val before = sync.all("list").size
        open(1)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Neue Liste")).performClick()
        compose.waitForIdle()
        type("", "Drogerie")
        again(ended)
        assertTrue(shows("Drogerie"))
        assertEquals(before, sync.all("list").size)
        end(); app.state.signOutOfView()
    }

    @Test fun aTableInANoteIsKept() {
        val note = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", 1.0).put("modified", 1.0).put("body",
            JSONArray().put(JSONObject().put("t", "title").put("x", "Plan")).put(Model.tableBlock(listOf(listOf("Mo", "Di"), listOf("a", "b"))))))
        open(0, Route.Editor(note.id))
        fun editor(view: android.view.View): io.github.veritasx1.linotes.ui.RichEditor? = view as? io.github.veritasx1.linotes.ui.RichEditor
            ?: (view as? android.view.ViewGroup)?.let { group -> (0 until group.childCount).firstNotNullOfOrNull { editor(group.getChildAt(it)) } }
        compose.runOnIdle {
            val it = editor(window.get().window.decorView)!!
            it.onOpenFile!!(it.toBlocks()[1])
        }
        compose.waitForIdle()
        type("Mo", "Montag")
        again(false)
        assertEquals("Montag", Model.tableRows(sync.get(note.id)!!.data.getJSONArray("body").getJSONObject(1))[0][0])
    }

    /** Where one was, per tab; what is gone meanwhile is left out. */
    @Test fun whereabouts() {
        sync.put("board", JSONObject().put("name", "Fort"), id = "f")
        open(2, Route.Board("b"), Route.Share("b"))
        app.state.stacks[1].add(Route.ListDetail("l")); app.state.stacks[0].add(Route.NoteList("tag:a:b")); app.state.stacks[3].add(Route.Plan("fehlt"))
        again(true)
        assertEquals(2, app.state.tab)
        assertEquals(listOf(listOf(Route.Folders, Route.NoteList("tag:a:b")), listOf(Route.Lists, Route.ListDetail("l")),
            listOf(Route.Boards, Route.Board("b"), Route.Share("b")), listOf(Route.Plans)), app.state.stacks.map { it.toList() })
        again(false)
        assertEquals("turning adds nothing", 3, app.state.stack.size)
    }

    @Test fun sharedTextBecomesOneNote() {
        val before = sync.all("note").size
        val intent = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, "Rezept")
        window = Robolectric.buildActivity(MainActivity::class.java, Intent(intent)).setup()
        val state = saved()
        window.destroy()
        LiNotesApplication::class.java.getDeclaredField("state").apply { isAccessible = true }.set(app, AppState(sync).apply { signedIn = true })
        window = Robolectric.buildActivity(MainActivity::class.java, Intent(intent)).setup(state)
        compose.waitForIdle()
        assertEquals(before + 1, sync.all("note").size)
    }

    /** c46b2541: closed with „Zurück“ and opened from the recent apps, the same request comes again – a new one still counts. */
    @Test fun aRequestFromTheRecentAppsIsNotDoneAgain() {
        fun asked(action: String) = Intent(action).setType("text/plain").putExtra(Intent.EXTRA_TEXT, "Rezept")
        for (action in listOf(Intent.ACTION_SEND, MainActivity.ACTION_NEW_NOTE)) {
            val before = sync.all("note").size
            window = Robolectric.buildActivity(MainActivity::class.java, asked(action).addFlags(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)).setup()
            compose.waitForIdle(); assertEquals(action, before, sync.all("note").size)
            window.newIntent(asked(action)); compose.waitForIdle(); assertEquals(action, before + 1, sync.all("note").size)
        }
    }

    private fun AppState.signOutOfView() { for (stack in stacks) while (stack.size > 1) stack.removeAt(stack.lastIndex); tab = 0; entered = false }
}

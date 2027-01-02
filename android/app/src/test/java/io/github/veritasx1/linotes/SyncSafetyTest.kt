package io.github.veritasx1.linotes

import android.content.Context
import android.content.ContextWrapper
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.Api
import io.github.veritasx1.linotes.data.E2E
import io.github.veritasx1.linotes.data.Keep
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.NotDone
import io.github.veritasx1.linotes.data.OfflineException
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.data.Vault
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.deleteWithContents
import io.github.veritasx1.linotes.ui.restoreNote
import io.github.veritasx1.linotes.ui.trashNote
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Cards 8c843b1c, d614aaa6 and bb77f3d7 against the real server of this repository, with several phones in one test. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SyncSafetyTest {
    @get:Rule val host = TestServer()
    /** The server after install.sh has taken an empty data directory. */
    @get:Rule val empty = TestServer()
    private var invites = 0
    @org.junit.Before fun keystore() = FakeKeyStore.install()

    /** A phone of its own: other files, other preferences. */
    private class Phone(private val name: String) : ContextWrapper(ApplicationProvider.getApplicationContext()) {
        private val root = File(baseContext.cacheDir, "phone-$name")
        override fun getFilesDir() = File(root, "files").apply { mkdirs() }
        override fun getCacheDir() = File(root, "cache").apply { mkdirs() }
        override fun getSharedPreferences(which: String, mode: Int) = baseContext.getSharedPreferences("$name-$which", mode)!!
        override fun getApplicationContext(): Context = this
    }

    private fun account(name: String): Triple<SyncEngine, E2E.Account, Phone> {
        val account = E2E.Account.create()
        val response = Api(host.url).register(host.invites[invites++], name, name.replaceFirstChar { it.uppercase() }, account.auth,
            E2E.Identity.create().exportSealed(account), name)
        val phone = Phone(name)
        val sync = SyncEngine(phone).apply { signIn(host.url, response, account); Model.ensureDefaults(this); syncNow() }
        return Triple(sync, account, phone)
    }

    private fun secondPhone(name: String, account: E2E.Account) = SyncEngine(Phone("$name-2")).apply {
        signIn(host.url, Api(host.url).login(name, account.auth, "zweites"), account); syncNow()
    }

    private fun SyncEngine.sync() { pushOnce(); pushOnce(); pullOnce() }
    private fun SyncEngine.note(vararg lines: String) = put("note", JSONObject().put("folder", Model.privateFolder(userId)).put("created", Model.now()).put("modified", Model.now())
        .put("body", body(*lines)))
    private fun body(vararg lines: String) = JSONArray(lines.map { JSONObject().put("t", "body").put("x", it) })
    private fun SyncEngine.lines(id: String) = get(id)!!.data.getJSONArray("body").let { b -> (0 until b.length()).map { b.getJSONObject(it).getString("x") } }
    private fun SyncEngine.lines(id: String, first: Int) = get(id)!!.data.getJSONArray("body").let { b -> (0 until first).map { b.getJSONObject(it).getString("x") } }
    @Suppress("UNCHECKED_CAST")
    private fun <T> SyncEngine.inside(name: String) = SyncEngine::class.java.getDeclaredField(name).apply { isAccessible = true }.get(this) as T
    private val SyncEngine.pending get() = inside<ArrayList<JSONObject>>("pending")
    /** A phone without a connection. */
    private fun SyncEngine.unplugged(what: () -> Unit) {
        val field = SyncEngine::class.java.getDeclaredField("api").apply { isAccessible = true }
        val api = field.get(this)
        field.set(this, Api("http://127.0.0.1:1", "x"))
        try { what() } finally { field.set(this, api) }
    }

    /** Everything that is kept on this phone, as text. */
    private fun Phone.kept() = filesDir.walk().filter { it.isFile }.joinToString("\n") { it.name + " " + it.readText(Charsets.ISO_8859_1) } +
        listOf("opened", "ui", "account").joinToString("\n") { getSharedPreferences(it, 0).all.toString() }

    // ---------------------------------------------------------------- attachments that wait (11b3c85b, ee856e8b)

    private fun file(name: String, bytes: ByteArray) = JSONObject().put("t", "file").put("n", name).put("m", "audio/ogg").put("b", bytes.size)
    private fun SyncEngine.files(id: String, list: String = "body") = get(id)?.data?.optJSONArray(list)?.let { b -> (0 until b.length()).map { b.getJSONObject(it) }.filter { it.has("f") } }.orEmpty()
    private val sound = ByteArray(40_000) { (it * 7).toByte() }

    /** Recorded without a connection, the app ended, and back: it is there once, here and on the other phone. */
    @Test
    fun aRecordingWaitsForTheServer() {
        val (sync, account, phone) = account("erika"); val other = secondPhone("erika", account)
        val note = sync.note("Besprechung"); sync.sync()
        val item = sync.waiting.keep("Aufnahme.ogg", "audio/ogg", note.id, "", file("Aufnahme.ogg", sound), sound)
        sync.unplugged { try { sync.waiting.send(item); fail() } catch (error: OfflineException) { } }
        assertEquals(0, sync.files(note.id).size); assertTrue(sound.contentEquals(sync.waiting.content(item)!!))
        val kept = File(phone.filesDir, "waiting").listFiles()!!; assertEquals(2, kept.size)
        for (one in kept) { assertFalse("Aufnahme.ogg" in one.readText(Charsets.ISO_8859_1)); assertFalse(String(sound, 0, 60, Charsets.ISO_8859_1) in one.readText(Charsets.ISO_8859_1)) }
        sync.stop()
        val again = SyncEngine(phone).apply { signIn(host.url, Api(host.url).login("erika", account.auth, "neu"), account); syncNow() }
        assertEquals(listOf("Aufnahme.ogg"), again.waiting.of(note.id, "").map { it.title }); assertTrue(sound.contentEquals(again.waiting.content(again.waiting.all().single())!!))
        assertTrue(again.waiting.sendAll()); assertTrue(again.waiting.sendAll()); again.sync(); other.syncNow()
        assertEquals(0, again.waiting.all().size); assertEquals(0, File(phone.filesDir, "waiting").listFiles()!!.size)
        for (one in listOf(again, other)) assertTrue(sound.contentEquals(one.fetchFile(one.files(note.id).single().getString("f"), null)))
    }

    /** Ended after the upload, or after it stood in the note: still once. */
    @Test
    fun brokenOffItIsThereOnce() {
        val (sync, _, _) = account("erika"); val note = sync.note("Besprechung"); sync.sync()
        val first = sync.waiting.keep("Eins.ogg", "audio/ogg", note.id, "", file("Eins.ogg", sound), sound)
        try { sync.waiting.send(first) { throw IllegalStateException("aus") }; fail() } catch (error: IllegalStateException) { }          // on the server, not in the note
        assertEquals(0, sync.files(note.id).size); assertTrue(sync.waiting.sendAll()); assertEquals(1, sync.files(note.id).size)
        val second = sync.waiting.keep("Zwei.ogg", "audio/ogg", note.id, "", file("Zwei.ogg", sound), sound)
        sync.waiting.send(second) { f -> sync.update(note.id) { it.getJSONArray("body").put(file("Zwei.ogg", sound).put("f", f)) } }          // the editor put it there
        assertEquals(listOf("Eins.ogg", "Zwei.ogg"), sync.files(note.id).map { it.getString("n") }); assertEquals(0, sync.waiting.all().size)
    }

    /** The note is gone, or locked by now: a note of its own. Moved into a shared folder: the others can open it. */
    @Test
    fun theNoteChangedMeanwhile() {
        val (sync, _, _) = account("erika"); val note = sync.note("Besprechung"); val locked = sync.note("Geheim"); sync.sync()
        sync.waiting.keep("Eins.ogg", "audio/ogg", note.id, "", file("Eins.ogg", sound), sound)
        sync.waiting.keep("Zwei.ogg", "audio/ogg", locked.id, "", file("Zwei.ogg", sound), sound)
        sync.delete(note.id); sync.update(locked.id) { it.remove("body"); it.put("enc", JSONObject().put("n", "x").put("c", "y")).put("title", "Geheim") }
        assertTrue(sync.waiting.sendAll()); assertEquals(0, sync.waiting.all().size); assertFalse(sync.get(locked.id)!!.data.has("body"))
        val own = sync.all("note").filter { sync.files(it.id).isNotEmpty() }
        assertEquals(setOf("Eins.ogg", "Zwei.ogg"), own.map { Model.title(it) }.toSet())
        for (one in own) assertTrue(sound.contentEquals(sync.fetchFile(sync.files(one.id).single().getString("f"), null)))
    }

    /** Card cd9286bf: what is only here is known before the phone is emptied – changes and files. */
    @Test
    fun whatIsOnlyHereIsCounted() {
        val (sync, _, _) = account("erika"); val note = sync.note("Besprechung"); sync.sync(); assertEquals(0, sync.unsent())
        sync.unplugged { sync.note("Unterwegs"); sync.update(note.id) { it.put("pinned", true) }; sync.waiting.keep("Eins.ogg", "audio/ogg", note.id, "", file("Eins.ogg", sound), sound) }
        assertEquals(3, sync.unsent()); assertTrue(sync.waiting.sendAll()); sync.sync(); assertEquals(0, sync.unsent())
    }

    /** On a card, and as evidence. Refused by the server it stays; no room: nothing half is left. After signing out nothing is. */
    @Test
    fun onCardsRefusedAndWithoutRoom() {
        val (sync, _, phone) = account("erika")
        val board = sync.put("board", JSONObject().put("name", "Garten").put("order", 1)).id
        val column = sync.put("column", JSONObject().put("board", board).put("name", "Offen").put("order", 1)).id
        val card = sync.put("card", JSONObject().put("board", board).put("column", column).put("title", "Zaun").put("order", 1)).id; sync.sync()
        for (list in listOf("files", "evidence")) sync.waiting.keep("Foto.jpg", "image/jpeg", card, list, JSONObject().put("n", "Foto.jpg").put("m", "image/jpeg").put("b", sound.size), sound)
        assertTrue(sync.waiting.sendAll()); for (list in listOf("files", "evidence")) assertEquals(1, sync.files(card, list).size)
        val folder = File(phone.filesDir, "waiting"); folder.deleteRecursively(); folder.writeText("")          // nothing can be written in there
        try { sync.waiting.keep("Foto.jpg", "image/jpeg", card, "files", JSONObject(), sound); fail() } catch (error: java.io.IOException) { }
        assertEquals(0, sync.waiting.all().size); folder.delete()
        val big = ByteArray(30 * 1024 * 1024)          // more than the server takes
        sync.waiting.keep("Film.mp4", "video/mp4", card, "files", JSONObject().put("n", "Film.mp4"), big); sync.waiting.sendAll()
        assertEquals(listOf("Film.mp4"), sync.waiting.of(card, "files").map { it.title }); assertEquals(1, sync.files(card, "files").size)
        sync.signOut(); assertEquals(0, sync.waiting.all().size); assertFalse(folder.exists())
    }

    /** Card 72d425ec: the answer to a waiting question came after signing out and brought name, server and state back. */
    @Test
    fun nothingIsLeftAfterSigningOut() {
        val (sync, _, phone) = account("erika")
        val note = sync.note("Merkwort Brombeere"); sync.sync(); sync.markOpened(note.id); sync.repairFiles()
        assertTrue("vorher steht es da", host.url in phone.kept() && "erika" in phone.kept())
        val waiting = kotlin.concurrent.thread { runCatching { sync.pullOnce(3) } }
        Thread.sleep(700); sync.signOut(); waiting.join(20_000)
        Thread.sleep(700)
        val left = phone.kept()
        for (word in listOf("rika", host.url, note.id, "Brombeere", "\"cursor\":[1-9]")) assertFalse("$word in $left", Regex(word).containsMatchIn(left))
        assertEquals(0, sync.all("note").size)
    }

    /** Passes everything on to the real server, but the answer to a pull only when [let] is open. */
    private inner class Slow : AutoCloseable {
        val asked = java.util.concurrent.CountDownLatch(1); val let = java.util.concurrent.CountDownLatch(1)
        @Volatile var holds = false
        private val server = java.net.ServerSocket(0, 20, java.net.InetAddress.getByName("127.0.0.1"))
        val url = "http://127.0.0.1:${server.localPort}"
        init { kotlin.concurrent.thread(isDaemon = true) { while (true) { val one = runCatching { server.accept() }.getOrNull() ?: break; kotlin.concurrent.thread(isDaemon = true) { runCatching { one.use(::pass) } } } } }
        private fun pass(one: java.net.Socket) {
            val from = java.io.BufferedInputStream(one.getInputStream()); val head = StringBuilder()
            while (!head.endsWith("\r\n\r\n")) { val c = from.read(); if (c < 0) return; head.append(c.toChar()) }
            val lines = head.trim().lines().filter { !it.startsWith("Connection:", true) } + "Connection: close"          // one question each, the end is the end
            val size = lines.firstOrNull { it.startsWith("Content-Length:", true) }?.substringAfter(':')?.trim()?.toInt() ?: 0
            val sent = ByteArray(size).also { java.io.DataInputStream(from).readFully(it) }
            val answer = java.net.URL(host.url).let { java.net.Socket(it.host, it.port) }.use { there ->
                there.getOutputStream().run { write((lines.joinToString("\r\n") + "\r\n\r\n").toByteArray()); write(sent); flush() }
                there.getInputStream().readBytes()
            }
            if (holds && head.startsWith("GET")) { asked.countDown(); let.await(20, java.util.concurrent.TimeUnit.SECONDS) }
            one.getOutputStream().run { write(answer); flush() }
        }
        override fun close() { let.countDown(); server.close() }
    }

    /** The same, but somebody else signed in before the answer came: their state is theirs. */
    @Test
    fun aLateAnswerDoesNotReachTheNextAccount() {
        val (erika, hers, _) = account("erika")
        repeat(5) { erika.note("Von Erika $it") }; erika.sync()
        val (other, max, _) = account("max")
        val his = other.note("Von Max"); other.sync()
        Slow().use { slow ->
            val sync = SyncEngine(Phone("beide")).apply { signIn(slow.url, Api(slow.url).login("erika", hers.auth, "x"), hers) }
            slow.holds = true
            val waiting = kotlin.concurrent.thread { runCatching { sync.pullOnce(0) } }
            assertTrue("the question is out", slow.asked.await(10, java.util.concurrent.TimeUnit.SECONDS))
            sync.signOut()
            sync.signIn(host.url, Api(host.url).login("max", max.auth, "y"), max)
            slow.let.countDown(); waiting.join(20_000)
            assertEquals("nothing pulled yet, so all of it comes", 0L, sync.inside<Long>("cursor"))
            assertEquals("max", sync.user!!.username); assertEquals(0, sync.all("note").size)
            sync.syncNow()
            assertEquals(listOf("Von Max"), sync.lines(his.id)); assertTrue(sync.all("note").none { it.data.toString().contains("Erika") })
        }
    }

    /** What was seen last of a shared note: no text of it is kept, and what older versions left there is changed over at the first start. */
    @Test
    fun seenTextIsNotKept() {
        val (sync, account, phone) = account("erika")
        val note = sync.note("Brombeere", "Zwei"); val locked = sync.note("Gesperrt"); sync.sync()
        fun shared(id: String, at: Double, enc: Boolean = false) = SyncObject(id, "note", "share-1", sync.userId,
            JSONObject().put("modified", at).apply { if (enc) put("enc", JSONObject()) }, false, 1, at, 99)
        val prefs = phone.getSharedPreferences("ui", 0)
        fun old(vararg lines: String) = JSONObject().put("t", 100.0).put("l", JSONArray(lines.map { "body:$it" }))
        prefs.edit().putString("seen-notes", JSONObject().put(note.id, old("Brombeere", "Zwei")).put("weg", old("Stachelbeere")).toString()).commit()
        val again = SyncEngine(phone); assertTrue(again.restore())
        assertFalse(prefs.all.toString(), Regex("beere").containsMatchIn(prefs.all.toString()))
        val now = shared(note.id, 5_000_000_000.0)
        assertEquals("the old one still counts", listOf(0), again.changesSinceSeen(now, body("Himbeere", "Zwei")))
        again.rememberSeen(now, body("Himbeere", "Zwei")); assertFalse(prefs.all.toString().contains("Himbeere")); assertFalse(again.unread(now))
        val next = SyncEngine(phone); assertTrue(next.restore())
        assertEquals(listOf(1), next.changesSinceSeen(shared(note.id, 5_000_000_100.0), body("Himbeere", "Drei")))
        // Locked: only when it was seen.
        next.rememberSeen(shared(locked.id, 5_000_000_000.0, true), body("Gesperrt"))
        assertFalse(JSONObject(prefs.getString("seen-notes", "")!!).getJSONObject(locked.id).has("h"))
        assertTrue(next.unread(shared(locked.id, 5_000_000_100.0, true))); assertEquals(null, next.changesSinceSeen(shared(locked.id, 5_000_000_100.0, true), body("Neu")))
        next.signOut(); assertFalse(prefs.contains("seen-notes"))
    }

    /** Signed out with an earlier version: what that one left behind goes at the next start. */
    @Test
    fun tracesOfAnEarlierSignOut() {
        val phone = Phone("frueher")
        File(phone.filesDir, "state-v2.json").writeText("""{"server":"https://notes.example.org","users":[{"id":3,"username":"erika","name":"Erika"}],"cursor":17,"pending":[],"remote":{}}""")
        phone.getSharedPreferences("ui", 0).edit().putString("seen-notes", "{\"n\":{\"l\":[\"body:Brombeere\"]}}").putString("files_checked", "3@https://notes.example.org").putInt("text-size", 2).commit()
        phone.getSharedPreferences("opened", 0).edit().putLong("note-1", 5).commit()
        val sync = SyncEngine(phone)
        val left = phone.kept()
        for (word in listOf("example.org", "rika", "Brombeere", "note-1")) assertFalse("$word in $left", word in left)
        assertEquals("choices for this device stay", 2, sync.textSize)
    }

    @Test
    fun twoPhonesOfOnePerson() {
        val (one, account) = account("erika")
        val card = one.put("card", JSONObject().put("title", "K").put("notes", "Anfang").put("board", Model.defaultBoard(one.userId)))
        val note = one.note("a", "b", "c")
        one.sync()
        val two = secondPhone("erika", account)

        one.update(card.id) { it.put("notes", "Anfang\n\n[Erika] ja") }
        two.update(card.id) { it.put("color", "red") }
        one.update(note.id) { it.put("body", body("A", "b", "c")) }
        two.update(note.id) { it.put("body", body("a", "b", "c", "d")) }
        one.sync(); two.sync(); one.sync()
        for (phone in listOf(one, two)) {
            assertEquals("Anfang\n\n[Erika] ja", phone.get(card.id)!!.data.getString("notes"))
            assertEquals("red", phone.get(card.id)!!.data.getString("color"))
            assertEquals(listOf("A", "b", "c", "d"), phone.lines(note.id))
            assertEquals(emptyList<String>(), phone.news.value)
            assertEquals(1, phone.all("note").size)
        }

        // The same line on both: theirs stays, mine lies beside it, and the person is told.
        one.update(note.id) { it.put("body", body("von eins", "b", "c", "d")) }
        two.update(note.id) { it.put("body", body("von zwei", "b", "c", "d")) }
        one.sync(); two.sync(); one.sync()
        assertEquals("von eins", one.lines(note.id)[0])
        assertEquals("von zwei (Konflikt)", one.lines(one.all("note").single { it.id != note.id }.id)[0])
        assertEquals(1, two.news.value.size)
        assertTrue(two.pending.isEmpty())
    }

    @Test
    fun conflictWaitsForTheServer() {
        val (one, account) = account("erika")
        val note = one.note("a")
        one.sync()
        val two = secondPhone("erika", account)
        one.update(note.id) { it.put("body", body("eins")) }; one.sync()
        two.update(note.id) { it.put("body", body("zwei")) }
        // The answer to the push arrives, the question about the other version does not.
        val resolve = SyncEngine::class.java.getDeclaredMethod("resolveConflict", Api::class.java, String::class.java).apply { isAccessible = true }
        val error = runCatching { resolve.invoke(two, Api("http://127.0.0.1:1", "x"), note.id) }.exceptionOrNull()?.cause
        assertTrue("$error", error is OfflineException)
        assertEquals(listOf("zwei"), two.lines(note.id))
        assertEquals(1, two.pending.size)
        two.sync()
        assertEquals(setOf("eins", "zwei (Konflikt)"), two.all("note").map { two.lines(it.id)[0] }.toSet())
    }

    /** The server took it, the connection broke before the answer: my own version is not somebody else's. */
    @Test
    fun lostAnswerMakesNoCopy() {
        val (sync) = account("erika")
        val note = sync.note("a")
        sync.sync()
        sync.update(note.id) { it.put("body", body("b")) }
        val before = sync.pending.map { it.toString() }
        val remote = sync.inside<LinkedHashMap<String, JSONObject>>("remote")
        val known = remote[note.id]!!
        sync.pushOnce()
        val marks = JSONArray(listOf(SyncEngine::class.java.getDeclaredMethod("fingerprint", JSONObject::class.java).apply { isAccessible = true }.invoke(sync, JSONObject(before.single()))))
        remote[note.id] = known
        sync.pending.add(JSONObject(before.single()).put("sent", marks))
        sync.update(note.id) { it.put("body", body("b und weiter")) }
        sync.sync()
        assertEquals(1, sync.all("note").size)
        assertEquals(listOf("b und weiter"), sync.lines(note.id))
        assertEquals(emptyList<String>(), sync.news.value)
    }

    @Test
    fun refusedStaysAndHoldsNobodyUp() {
        val (sync, _, phone) = account("erika")
        val wrong = sync.put("unsinn", JSONObject().put("name", "Geht nicht"))
        val note = sync.note("geht")
        sync.sync()
        assertEquals(1, sync.rejectedCount.value)
        assertEquals("Geht nicht", sync.rejected().single().title)
        assertNotNull(sync.get(wrong.id))
        assertNotNull(sync.api!!.getObject(note.id))
        // The next start still knows it and sends it once more.
        SyncEngine(phone).run {
            assertTrue(restore())
            assertEquals(1, rejectedCount.value)
            retryRejected()
            assertEquals(0, rejectedCount.value)
            sync()
            assertEquals(1, rejectedCount.value)
            discardRejected(wrong.id)
            assertEquals(0, rejectedCount.value)
            assertNull(get(wrong.id))
        }
    }

    @Test
    fun outOfReachIsKeptAsMyOwnNote() {
        val (erika) = account("erika")
        val (max) = account("max")
        erika.pullOnce()
        val list = erika.put("board", JSONObject().put("name", "Zusammen"))
        val card = erika.put("card", JSONObject().put("board", list.id).put("title", "Garten").put("notes", "Plan"))
        erika.setSharing(list.id, listOf(max.userId))
        erika.sync(); max.sync()
        assertEquals("Plan", max.get(card.id)!!.data.getString("notes"))
        max.update(card.id) { it.put("notes", "Plan\nvon Max") }
        erika.setSharing(list.id, emptyList()); erika.sync()
        max.sync()
        assertNull(max.get(card.id))
        val kept = max.all("note").single()
        assertNull(kept.share)
        assertEquals(listOf("Garten (Konflikt)", "Plan", "von Max"), max.lines(kept.id))
        assertEquals(1, max.news.value.size)
        assertTrue(max.pending.isEmpty())
    }

    /** 783ce6d6: "Gesperrt" was empty as soon as only the titles were on the phone. */
    @Test
    fun lockedNotesAreListedWhenOnlyTheirTitleIsHere() {
        val (erika) = account("erika")
        erika.pullOnce()
        val (vault, key) = Vault.create("geheim1", "")
        erika.put("vault", vault, null, "vault-${erika.userId}")
        erika.put("note", JSONObject().put("body", body("offen", "zweite Zeile")))
        val locked = erika.put("note", JSONObject().put("title", "Pass").put("enc", Vault.sealBody(key, body("Pass", "123"))))
        erika.sync()
        fun listed() = io.github.veritasx1.linotes.ui.notesFor(erika, "locked").first.map { it.id }
        assertEquals(listOf(locked.id), listed())
        erika.setKeepDefault(Keep.SERVER); erika.sync(); erika.evict()
        assertTrue(erika.get(locked.id)!!.evicted && !erika.get(locked.id)!!.data.has("enc"))
        assertEquals(listOf(locked.id), listed())
        // The number in the overview and the templates ask the same way; nobody asks for "enc" there any more.
        val screen = java.io.File("src/main/java/io/github/veritasx1/linotes/ui/NotesScreens.kt").readText()
        assertFalse("has(\"enc\")" in screen)
    }

    @Test
    fun lockedNotesStayPrivate() {
        val (erika) = account("erika")
        val (max) = account("max")
        erika.pullOnce()
        val folder = erika.put("folder", JSONObject().put("name", "Reise"))
        val open = erika.put("note", JSONObject().put("folder", folder.id).put("body", body("offen")))
        val (vault, key) = Vault.create("geheim1", "")
        erika.put("vault", vault, null, "vault-${erika.userId}")
        val locked = erika.put("note", JSONObject().put("folder", folder.id).put("title", "Pass").put("enc", Vault.sealBody(key, body("Pass", "123"))))
        erika.sync()
        assertEquals(1, erika.lockedInside(folder.id))
        // Also when only its title is still on the phone.
        erika.setKeepDefault(Keep.SERVER); erika.sync()
        assertTrue(erika.evict() >= 1 || erika.get(locked.id)!!.evicted)
        assertTrue(Model.isLocked(erika.get(locked.id)!!))
        assertFalse(Model.isLocked(erika.get(open.id)!!))
        assertEquals(1, erika.lockedInside(folder.id))
        val share = erika.setSharing(folder.id, listOf(max.userId))
        assertEquals(share, erika.get(open.id)!!.share)
        assertNull(erika.get(locked.id)!!.share)
        erika.sync(); max.sync()
        assertEquals(listOf("offen"), max.lines(open.id))
        assertNull(max.get(locked.id))
        assertEquals("123", Vault.openBody(key, erika.complete(erika.get(locked.id)!!).data.getJSONObject("enc")).getJSONObject(1).getString("x"))
    }

    /** Only the title is on the phone: moving and sharing take the content along, and without a connection nothing happens. */
    @Test
    fun halfANoteIsNeverWritten() {
        val (erika) = account("erika")
        val (max) = account("max")
        erika.pullOnce()
        val folder = erika.put("folder", JSONObject().put("name", "Reise"))
        val note = erika.note("Titel", "viel Text")
        erika.setSharing(folder.id, listOf(max.userId))
        erika.setKeepDefault(Keep.SERVER)
        erika.sync(); erika.evict()
        assertTrue(erika.get(note.id)!!.evicted)
        erika.unplugged {
            try { erika.moveNote(note.id, erika.get(folder.id)!!); fail("ohne Verbindung verschoben") } catch (expected: NotDone) { }
        }
        assertNull(erika.get(note.id)!!.share)
        assertTrue(erika.pending.none { it.getString("id") == note.id })
        try { erika.put("note", erika.get(note.id)!!.data, null, note.id); fail("halbe Notiz geschrieben") } catch (expected: IllegalStateException) { }
        erika.moveNote(note.id, erika.get(folder.id)!!)
        erika.sync(); max.sync()
        assertEquals(listOf("Titel", "viel Text"), max.lines(note.id))
    }

    /** fcd46610: what a menu says is done is done, also if only the title is on the phone – or nothing at all. */
    @Test
    fun whatIsOnlyOnTheServerIsFetchedFirst() {
        val (erika, account) = account("erika"); erika.pullOnce()
        val folder = erika.put("folder", JSONObject().put("name", "Reise"))
        val notes = (1..4).map { erika.note("Titel $it", "viel Text") }
        notes.drop(2).forEach { note -> erika.update(note.id) { it.put("folder", folder.id) } }
        erika.setKeepDefault(Keep.SERVER)
        fun away() { erika.sync(); erika.evict(); notes.forEach { assertTrue(it.id, erika.get(it.id)!!.evicted) } }
        away()
        erika.unplugged {
            try { erika.change(notes[0].id) { it.put("trashed", 1.0) }; fail("ohne Verbindung geändert") } catch (expected: NotDone) { }
            try { deleteWithContents(erika, erika.get(folder.id)!!); fail("ohne Verbindung gelöscht") } catch (expected: NotDone) { }
        }
        assertNotNull(erika.get(folder.id)); assertTrue(erika.pending.isEmpty())
        erika.change(notes[0].id) { it.put("trashed", 1.0) }
        erika.change(notes[1].id) { it.put("pinned", true) }
        deleteWithContents(erika, erika.get(folder.id)!!)
        erika.sync()
        val other = secondPhone("erika", account)
        assertNull(other.get(folder.id))
        assertEquals(listOf(true, false, true, true), notes.map { other.get(it.id)!!.data.has("trashed") })
        assertTrue(other.get(notes[1].id)!!.data.optBoolean("pinned"))
        notes.forEachIndexed { at, note -> other.complete(other.get(note.id)!!); assertEquals(listOf("Titel ${at + 1}", "viel Text"), other.lines(note.id)) }
        erika.change(notes[1].id) { it.remove("pinned") }
        away()
        assertNull(erika.restoreNote(notes[0].id))
        assertEquals("Notizen", erika.restoreNote(notes[2].id))
        erika.sync(); other.sync()
        assertEquals(listOf(false, false, false, true), notes.map { other.get(it.id)!!.data.has("trashed") })
        other.complete(other.get(notes[2].id)!!); assertEquals(listOf("Titel 3", "viel Text"), other.lines(notes[2].id))
        assertEquals(Model.privateFolder(erika.userId), other.get(notes[2].id)!!.data.getString("folder"))
    }

    /** The same from the menu: the sentence comes when it is so, and a whole note is locked, never half of one. */
    @Test
    fun theMenuSaysWhatIsSo() {
        val (erika) = account("erika"); erika.pullOnce()
        val note = erika.note("Titel", "viel Text")
        erika.setKeepDefault(Keep.SERVER); erika.sync(); erika.evict()
        val state = AppState(erika).apply { signedIn = true }
        fun said(text: String) {
            val until = System.currentTimeMillis() + 20_000
            while (state.toast != text && System.currentTimeMillis() < until) { org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle(); Thread.sleep(20) }
            assertEquals(text, state.toast)
        }
        erika.unplugged { trashNote(state, erika.get(note.id)!!); said("„Titel“ ließ sich nicht vom Server laden. Es wurde nichts geändert.") }
        assertFalse(erika.get(note.id)!!.data.has("trashed"))
        trashNote(state, erika.get(note.id)!!); said("In „Zuletzt gelöscht“ verschoben")
        assertTrue(erika.get(note.id)!!.data.has("trashed"))
        erika.sync(); erika.evict(); assertTrue(erika.get(note.id)!!.evicted)
        restoreNote(state, erika.get(note.id)!!); said("Notiz wiederhergestellt")
        assertFalse(erika.get(note.id)!!.data.has("trashed")); assertEquals(listOf("Titel", "viel Text"), erika.lines(note.id))
    }

    /** b12a85f8: tidying up into an own folder takes the note away from nobody; where it does, that is known before. */
    @Test
    fun sharedOnItsOwnItStaysSo() {
        val (erika) = account("erika"); val (max) = account("max"); erika.pullOnce()
        val own = erika.put("folder", JSONObject().put("name", "Haushalt")); val team = erika.put("folder", JSONObject().put("name", "Team"))
        val note = erika.note("Rezept", "Mehl")
        val share = erika.setSharing(note.id, listOf(max.userId))
        assertFalse(erika.losesByMoving(note.id, own.id))
        erika.moveNote(note.id, own); erika.sync(); max.sync()
        assertEquals(share, erika.get(note.id)!!.share); assertEquals(own.id, erika.get(note.id)!!.data.getString("folder"))
        assertEquals(listOf("Rezept", "Mehl"), max.lines(note.id))
        erika.setSharing(team.id, listOf(max.userId))
        assertFalse(erika.losesByMoving(note.id, team.id))
        assertFalse(erika.losesInsideBySharing(own.id, listOf(max.userId)))
        assertTrue(erika.losesInsideBySharing(own.id, listOf(max.userId + 1000))); assertTrue(erika.losesInsideBySharing(own.id, emptyList()))
        // A list, a board and a plan the same: shared with nobody who sees the folder, that is known before.
        val alone = erika.put("folder", JSONObject().put("name", "Nur ich")); erika.setSharing(note.id, listOf(max.userId))
        for (kind in listOf("list", "board", "plan")) {
            val one = erika.put(kind, JSONObject().put("name", "Einzeln")); val its = erika.setSharing(one.id, listOf(max.userId))
            assertFalse(kind, erika.losesByMoving(one.id, alone.id)); assertFalse(kind, erika.losesByMoving(one.id, team.id))
            erika.moveToFolder(one.id, alone.id); assertEquals(kind, its, erika.get(one.id)!!.share)
        }
        // Out of a shared folder it is private, as before.
        erika.moveNote(note.id, erika.get(team.id)!!); erika.moveNote(note.id, own); erika.sync(); max.sync()
        assertNull(erika.get(note.id)!!.share); assertNull(max.get(note.id))
    }

    /** a764007c: out of a shared folder that is gone the note comes back private, and its file still opens. */
    @Test
    fun restoredOutOfADeletedSharedFolder() {
        val (erika, account) = account("erika"); val (max) = account("max"); erika.pullOnce()
        val folder = erika.put("folder", JSONObject().put("name", "Reise"))
        val share = erika.setSharing(folder.id, listOf(max.userId))!!
        val note = erika.put("note", JSONObject().put("folder", folder.id).put("created", Model.now()).put("modified", Model.now()).put("body", body("Titel")), share)
        erika.sync()
        val reference = erika.uploadFile(sound, share)
        erika.update(note.id) { it.getJSONArray("body").put(file("Ton.ogg", sound).put("f", reference)) }
        val solo = erika.note("Allein"); erika.update(solo.id) { it.put("folder", folder.id) }
        erika.setSharing(solo.id, listOf(max.userId))
        erika.sync(); max.sync(); assertNotNull(max.get(note.id))
        deleteWithContents(erika, erika.get(folder.id)!!); erika.sync()
        assertEquals("Notizen", erika.restoreNote(note.id)); assertEquals("Notizen", erika.restoreNote(solo.id))
        erika.sync(); max.sync()
        assertNull(erika.get(note.id)!!.share); assertNull(max.get(note.id))
        assertEquals(listOf("Allein"), max.lines(solo.id)); assertFalse(max.get(solo.id)!!.data.has("trashed"))
        val other = secondPhone("erika", account)
        assertTrue(other.fetchFile(other.files(note.id).single().getString("f"), other.get(note.id)!!.share).contentEquals(sound))
    }

    /** The first time a note with a picture is shared: the server must know the share before the picture comes. */
    @Test
    fun picturesOfANewShareOpenForEverybody() {
        val (erika, _, phone) = account("erika")
        val (max) = account("max")
        erika.pullOnce()
        val picture = erika.uploadFile(byteArrayOf(1, 2, 3), null)
        val note = erika.note("Bild")
        erika.update(note.id) { it.getJSONArray("body").put(JSONObject().put("t", "image").put("f", picture)) }
        erika.sync()
        val share = erika.setSharing(note.id, listOf(max.userId))
        erika.sync(); max.sync()
        val reference = max.get(note.id)!!.data.getJSONArray("body").getJSONObject(1).getString("f")
        assertEquals(listOf<Byte>(1, 2, 3), max.fetchFile(reference, share).toList())
        File(phone.cacheDir, "sealed").deleteRecursively()
        assertEquals(listOf<Byte>(1, 2, 3), erika.fetchFile(reference, share).toList())
    }

    /** What an earlier version left behind with the old key is transferred once; what is well stays as it is. */
    @Test
    fun picturesLeftBehindAreTransferredOnce() {
        val (erika) = account("erika")
        val (max) = account("max")
        erika.pullOnce()
        val note = erika.note("Bilder")
        erika.sync()
        val share = erika.setSharing(note.id, listOf(max.userId))
        erika.sync()
        val left = erika.uploadFile(byteArrayOf(1, 2, 3), null)
        val well = erika.uploadFile(byteArrayOf(4, 5), share)
        erika.update(note.id) { for (f in listOf(left, well)) it.getJSONArray("body").put(JSONObject().put("t", "image").put("f", f)) }
        erika.sync(); max.sync()
        fun SyncEngine.file(at: Int) = get(note.id)!!.data.getJSONArray("body").getJSONObject(at).getString("f")
        assertTrue(runCatching { max.fetchFile(max.file(1), share) }.isFailure)

        erika.unplugged { erika.repairFiles() }                     // nothing done, nothing noted
        assertEquals(left, erika.file(1))
        erika.repairFiles(); erika.sync(); max.sync()
        assertEquals(listOf<Byte>(1, 2, 3), max.fetchFile(max.file(1), share).toList())
        assertEquals(well, max.file(2))
        assertEquals("Bilder", max.lines(note.id, 1).single())

        val moved = erika.file(1)
        erika.repairFiles()
        assertEquals(moved, erika.file(1))
    }

    /** Two halves of a connection: whatever fails, everything written without a server is still there and still opens. */
    @Test
    fun failedConnectChangesNothing() {
        val phone = Phone("ohne")
        val sync = SyncEngine(phone).apply { startLocal("Erika"); Model.ensureDefaults(this) }
        val note = sync.note("ohne Server geschrieben")
        val response = Api(host.url).register(host.invites[0], "erika", "Erika", sync.account!!.auth, sync.identity!!.exportSealed(sync.account!!), "x")
        assertTrue(runCatching { sync.connectLocal("http://127.0.0.1:1", response, sync.account!!) }.isFailure)
        // The other half: the account's answer cannot be used once everything has been fetched.
        val broken = JSONObject(response.toString()).put("identity", JSONObject())
        assertTrue(runCatching { sync.connectLocal(host.url, broken, sync.account!!) }.isFailure)
        assertTrue(sync.isLocal)
        assertEquals(listOf("ohne Server geschrieben"), sync.lines(note.id))
        sync.stop()
        SyncEngine(phone).run {
            assertTrue(restore())
            assertTrue(isLocal)
            assertEquals(listOf("ohne Server geschrieben"), lines(note.id))
            connectLocal(host.url, response, account!!)
            assertFalse(isLocal)
        }
        SyncEngine(phone).run { assertTrue(restore()); assertFalse(isLocal); assertEquals(listOf("ohne Server geschrieben"), lines(note.id)) }
    }

    /** What an open sheet writes back never undoes what others did meanwhile. */
    @Test
    fun openSheetKeepsOthersComment() {
        val sync = SyncEngine(Phone("blatt")).apply { startLocal("Erika"); Model.ensureDefaults(this) }
        val card = sync.put("card", JSONObject().put("title", "K").put("notes", "alt"))
        val opened = JSONObject(card.data.toString())
        sync.update(card.id) { it.put("notes", "alt\n\n[Max] Kommentar") }
        sync.putOver(card.id, opened, JSONObject(opened.toString()).put("color", "red"))
        assertEquals("alt\n\n[Max] Kommentar", sync.get(card.id)!!.data.getString("notes"))
        assertEquals("red", sync.get(card.id)!!.data.getString("color"))
    }

    // --- card e83048c3: deleted on one phone without a connection, written on at the other ---

    private val writes: (JSONObject) -> Unit = { data ->
        when { data.has("body") -> data.put("body", body("wichtig neu")); data.has("text") -> data.put("text", "wichtig neu"); data.has("notes") -> data.put("notes", "wichtig neu"); else -> data.put("name", "wichtig neu") }
    }

    /** [make] on one phone, [deletes] there and [change] on the other; who sends first must not matter. Returns both for the checks. */
    private fun apart(name: String, make: SyncEngine.() -> String, deletes: SyncEngine.(String) -> Unit, change: (JSONObject) -> Unit, check: (SyncEngine, String) -> Unit) {
        val (one, account, _) = account(name); val two = secondPhone(name, account)
        for (first in listOf("gelöscht", "geschrieben")) {
            val id = one.make(); one.sync(); two.sync()
            one.deletes(id); two.update(id, change)!!
            repeat(3) { for (phone in if (first == "gelöscht") listOf(one, two) else listOf(two, one)) phone.sync() }
            for (phone in listOf(one, two)) {
                check(phone, id)
                assertEquals("$first zuerst: nothing waits for ever", 0, phone.pending.size)
            }
        }
    }

    private fun SyncEngine.board(): String = put("board", JSONObject().put("name", "Projekt").put("order", 1)).id
    private fun SyncEngine.column(board: String): String = put("column", JSONObject().put("board", board).put("name", "Offen").put("order", 0)).id
    private fun SyncEngine.card(board: String, column: String): String =
        put("card", JSONObject().put("board", board).put("column", column).put("title", "K").put("notes", "alt").put("order", 1)).id
    private fun SyncEngine.item(list: String): String = put("item", JSONObject().put("list", list).put("text", "alt").put("order", 1)).id
    private fun SyncEngine.list(): String = put("list", JSONObject().put("name", "Einkauf").put("order", 1)).id
    /** As the screens do it: what is inside first. */
    private fun SyncEngine.deleteWith(id: String) {
        for (child in all("item") + all("card") + all("column")) if (listOf("list", "column", "board").any { child.data.optString(it) == id }) delete(child.id)
        delete(id)
    }

    @Test
    fun aDeletedNoteThatWasWrittenOnStays() =
        apart("erika", { note("alt").id }, { delete(it) }, writes) { phone, id -> assertEquals(listOf("wichtig neu"), phone.lines(id)) }

    @Test
    fun aDeletedCardAndItemThatWereWrittenOnStay() {
        apart("erika", { board().let { card(it, column(it)) } }, { delete(it) }, writes) { phone, id -> assertEquals("wichtig neu", phone.get(id)!!.data.getString("notes")) }
        apart("max", { item(list()) }, { delete(it) }, writes) { phone, id -> assertEquals("wichtig neu", phone.get(id)!!.data.getString("text")) }
    }

    /** Board, column and card deleted in one go, the card written on: it is there, and so is its place. */
    @Test
    fun whatStaysKeepsItsPlace() {
        apart("erika", { board().let { card(it, column(it)) } }, { deleteWith(get(it)!!.data.getString("board")) }, writes) { phone, id ->
            val card = phone.get(id)!!.data
            assertEquals("wichtig neu", card.getString("notes"))
            assertEquals("Projekt", phone.get(card.getString("board"))!!.data.getString("name")); assertEquals("Offen", phone.get(card.getString("column"))!!.data.getString("name"))
        }
        apart("max", { item(list()) }, { deleteWith(get(it)!!.data.getString("list")) }, writes) { phone, id ->
            val item = phone.get(id)!!.data
            assertEquals("wichtig neu", item.getString("text")); assertEquals("Einkauf", phone.get(item.getString("list"))!!.data.getString("name"))
        }
    }

    /** One item written on does not bring the others back, and a column does not bring back its old cards. */
    @Test
    fun theRestStaysDeleted() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account)
        for (order in listOf(listOf(one, two), listOf(two, one))) {
            val list = one.list(); val kept = one.item(list); val other = one.item(list); one.sync(); two.sync()
            one.deleteWith(list); two.update(kept, writes)
            repeat(3) { order.forEach { it.sync() } }
            for (phone in order) { assertNotNull(phone.get(kept)); assertNotNull(phone.get(list)); assertNull(phone.get(other)) }
        }
    }

    /** Only put in another order meanwhile: nobody wants it back for that. And what nobody touched is deleted as ever. */
    @Test
    fun onlyMovedStaysDeleted() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account)
        val list = one.list(); val moved = one.item(list); val untouched = one.item(list); one.sync(); two.sync()
        one.delete(moved); one.delete(untouched); two.update(moved) { it.put("order", 7) }
        repeat(3) { two.sync(); one.sync() }
        for (phone in listOf(one, two)) { assertNull(phone.get(moved)); assertNull(phone.get(untouched)); assertEquals(0, phone.pending.size) }
    }

    /** Card f57be3f1: single entries of the file are damaged – the version before it opens, the damaged one is put aside. */
    @Test
    fun oneDamagedEntryGivesTheFileBefore() {
        val (sync, _, phone) = account("erika")
        sync.note("bleibt"); sync.sync(); sync.note("bleibt auch"); sync.sync()
        val file = File(phone.filesDir, "state-v2.json"); Thread.sleep(700)
        val good = file.readText()
        for (broken in listOf("5", "{}", "null", "\"x\"")) for (where in listOf("remote", "pending")) {
            File(phone.filesDir, "state-v2.vorige.json").writeText(good)
            val all = JSONObject(good)
            val value = org.json.JSONTokener(broken).nextValue()
            if (where == "remote") all.getJSONObject("remote").put("kaputt", value) else all.put("pending", JSONArray().put(value))
            file.writeText(all.toString())
            val before = phone.filesDir.list()!!.count { "beschaedigt" in it }
            val again = SyncEngine(phone)
            assertTrue("$where $broken", again.restore())
            assertEquals("$where $broken", setOf("bleibt", "bleibt auch"), again.all("note").map { it.data.getJSONArray("body").getJSONObject(0).getString("x") }.toSet())
            assertEquals("$where $broken", before + 1, phone.filesDir.list()!!.count { "beschaedigt" in it })
        }
    }

    /** A card only moved here does not bring back the board somebody deleted; its text does. */
    @Test
    fun aMovedCardDoesNotKeepTheBoard() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account)
        for (written in listOf(false, true)) {
            val board = one.board(); val card = one.card(board, one.column(board)); one.sync(); two.sync()
            one.deleteWith(board); one.sync()
            two.update(card) { if (written) writes(it) else it.put("order", 9) }
            two.pullOnce()                          // hears of it before it can send
            assertEquals(written, two.get(board) != null)
        }
    }

    /** The phone that deleted the board hears of the writing much later, from one that does not know the rule: the board still comes back. */
    @Test
    fun whatArrivesLaterKeepsItsPlace() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account)
        for (from in listOf("here", "elsewhere")) {
            val board = one.board(); val card = one.card(board, one.column(board)); one.sync(); two.sync()
            val old = JSONObject(two.inside<Map<String, JSONObject>>("remote")[card].toString())
            if (from == "here") one.deleteWith(board) else two.deleteWith(board)
            one.sync(); two.sync(); one.sync()
            assertNull(from, one.get(board))
            // The card's own text again, as another app would send it: newer than the deletion.
            val gone = one.inside<Map<String, JSONObject>>("remote")[card]!!
            Api(host.url).login("erika", account.auth, "ältere App").let { Api(host.url, it.getString("token")) }.push(JSONArray().put(JSONObject(old.toString())
                .put("base", gone.getLong("version")).put("deleted", false).put("strict", false)))
            one.sync()
            assertNotNull("$from: card", one.get(card)); assertNotNull("$from: board", one.get(board)); assertNotNull("$from: column", one.get(one.get(card)!!.data.getString("column")))
        }
    }

    /** Two phones bring the same board back: it is one board, and nobody gets a copy. */
    @Test
    fun broughtBackTwiceIsStillOne() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account)
        val three = SyncEngine(Phone("erika-3")).apply { signIn(host.url, Api(host.url).login("erika", account.auth, "drittes"), account); syncNow() }
        val board = one.board(); val column = one.column(board); val first = one.card(board, column); val second = one.card(board, column)
        val phones = listOf(one, two, three); phones.forEach { it.sync() }; phones.forEach { it.sync() }
        one.deleteWith(board); one.sync()
        two.update(first, writes); three.update(second, writes)
        two.pullOnce(); three.pullOnce()
        repeat(4) { phones.forEach { it.sync() } }
        for (phone in phones) {
            assertEquals(listOf("Projekt"), phone.all("board").map { it.data.getString("name") }.filter { it.startsWith("Projekt") })
            assertEquals(1, phone.all("column").count { it.data.getString("board") == board }); assertEquals(0, phone.pending.size)
            for (card in listOf(first, second)) assertEquals("wichtig neu", phone.get(card)!!.data.getString("notes"))
        }
    }

    /** My own text, sent a moment ago without an answer, then deleted here: that is no one else's writing. */
    @Test
    fun whatIWroteMyselfStaysDeleted() {
        val (one, _, _) = account("erika")
        val note = one.note("alt"); one.sync()
        one.update(note.id) { it.put("body", body("neu")) }
        val waiting = JSONObject(one.pending.single().toString())
        one.sync()                                   // the server has it …
        one.delete(note.id)
        one.pending.single().put("base", waiting.getLong("base")).put("ancestor", waiting.get("ancestor"))      // … but the answer got lost:
            .put("sent", JSONArray().put(SyncEngine::class.java.getDeclaredMethod("fingerprint", JSONObject::class.java).apply { isAccessible = true }.invoke(one, one.inside<Map<String, JSONObject>>("remote")[note.id])))
        repeat(3) { one.sync() }
        assertNull(one.get(note.id)); assertEquals(0, one.pending.size)
    }

    // ---- a new notes password (21bc1cb8) ----

    private fun SyncEngine.threeLocked(): List<String> {
        val (vault, key) = Vault.create("alt", "")
        put("vault", vault, null, "vault-$userId")
        return listOf("Eins", "Zwei", "Drei").map { put("note", JSONObject().put("title", it).put("enc", Vault.sealBody(key, body(it)))).id }.also { sync() }
    }

    /** The locked notes this password opens on this device. */
    private fun SyncEngine.readable(password: String): Set<String> {
        val vault = get("vault-$userId")!!.data; val key = Vault.unlock(vault, password)
        return all("note").filter { Model.isLocked(it) }.mapNotNull { n -> runCatching { Vault.openBody(key, n.data.getJSONObject("enc"), vault).getJSONObject(0).getString("x") }.getOrNull() }.toSet()
    }
    private val three = setOf("Eins", "Zwei", "Drei")
    private fun wrong(what: () -> Unit) = try { what(); fail("falsches Passwort erwartet") } catch (expected: Vault.WrongPassword) { }

    @Test
    fun aDamagedLockedNoteChangesNothing() {
        val (sync) = account("erika"); val ids = sync.threeLocked()
        sync.update(ids[1]) { d -> d.getJSONObject("enc").let { it.put("c", (if (it.getString("c")[0] != 'B') "B" else "C") + it.getString("c").drop(1)) } }; sync.sync()
        val before = ids.map { sync.get(it)!!.data.toString() }
        try { sync.changeVault("alt", "neu", ""); fail("NotDone erwartet") } catch (expected: NotDone) { assertTrue(expected.message, "„Zwei“" in expected.message!!) }
        assertEquals(before, ids.map { sync.get(it)!!.data.toString() }); assertEquals(0, sync.pending.size)
        assertEquals(setOf("Eins", "Drei"), sync.readable("alt")); wrong { sync.readable("neu") }
    }

    @Test
    fun theNewPasswordOpensAllAndKeepsTheFormerKeys() {
        val (sync) = account("erika"); sync.threeLocked(); val first = Vault.unlock(sync.get("vault-${sync.userId}")!!.data, "alt")
        val (key, count) = sync.changeVault("alt", "neu", "Katze")
        assertEquals(3, count); assertEquals(three, sync.readable("neu")); wrong { sync.readable("alt") }
        for (note in sync.all("note").filter { Model.isLocked(it) }) Vault.openBody(key, note.data.getJSONObject("enc"))
        val (third) = sync.changeVault("neu", "drei", "")
        assertEquals(listOf(key, first).map { it.toList() }, Vault.former(sync.get("vault-${sync.userId}")!!.data, third).map { it.toList() })
    }

    /** The phone dies after any part of it has reached the server: another device opens every note with the password that counts there. */
    @Test
    fun endedWhileSendingEveryNoteStaysReadable() {
        for (sent in 0..4) {
            val (one, account) = account("erika$sent"); one.threeLocked()
            one.changeVault("alt", "neu", "")
            assertEquals(listOf("vault", "note", "note", "note"), one.pending.map { it.getString("kind") })
            while (one.pending.size > sent) one.pending.removeAt(one.pending.size - 1)
            one.pushOnce()
            assertEquals("$sent", three, secondPhone("erika$sent", account).readable(if (sent > 0) "neu" else "alt"))
        }
    }

    @Test
    fun aNoteWrittenOfflineWithTheOldPasswordStaysReadable() {
        val (one, account) = account("erika"); val ids = one.threeLocked(); val two = secondPhone("erika", account)
        val old = Vault.unlock(two.get("vault-${two.userId}")!!.data, "alt")
        one.changeVault("alt", "neu", ""); one.sync()
        two.put("note", JSONObject().put("title", "Zwei").put("enc", Vault.sealBody(old, body("Zwei, weiter"))), null, ids[1]); repeat(2) { two.sync() }; one.sync()
        for (sync in listOf(one, two)) {
            val found = sync.readable("neu")
            assertTrue("$found", found.containsAll(setOf("Eins", "Drei", "Zwei, weiter"))); assertEquals(sync.all("note").count { Model.isLocked(it) }, found.size)
        }
    }

    /** 2ab6d7bd: an older LiNotes changed it and does not hand on the key from before. What was written with that opens with the new password all the
     *  same, as soon as it was entered on the device that wrote it. */
    @Test
    fun whatWasTypedIsPutAsideUntilTheNewPasswordIsEntered() {
        val (one, account) = account("erika"); one.threeLocked(); val two = secondPhone("erika", account); val id = "vault-${one.userId}"
        val old = Vault.unlock(one.get(id)!!.data, "alt"); val (data, key) = Vault.create("neu", "")
        for (note in one.all("note").filter { Model.isLocked(it) }) one.update(note.id) { it.put("enc", Vault.sealBody(key, Vault.openBody(old, it.getJSONObject("enc")))) }
        one.put("vault", data, null, id); one.sync(); two.sync()
        two.put("note", JSONObject().put("title", "Vier").put("enc", Vault.sealBody(old, body("Vier")))); two.sync(); assertEquals(0, two.unsent())
        // as after a restart: nothing was written there since
        val later = secondPhone("erika", account); later.sync(); later.keepSpare(old); assertEquals("not written here, but the old one did not know it", 1, later.unsent())
        two.keepSpare(old); assertEquals("only here it can be opened", 1, two.unsent()); one.sync()
        assertEquals(three, one.readable("neu"))
        two.sealAnew(Vault.unlock(two.get(id)!!.data, "neu")); two.sync(); one.sync(); assertEquals(0, two.unsent())
        assertEquals(three + "Vier", one.readable("neu"))
        for (note in one.all("note").filter { Model.isLocked(it) }) Vault.openBody(key, note.data.getJSONObject("enc"))          // without „frueher“
    }

    @Test
    fun twoDevicesOneAfterTheOtherAndWithoutAConnection() {
        val (one, account) = account("erika"); one.threeLocked(); val two = secondPhone("erika", account)
        one.unplugged { try { one.changeVault("alt", "neu", ""); fail("NotDone erwartet") } catch (expected: NotDone) { } }
        assertEquals(three, one.readable("alt")); assertEquals(0, one.pending.size)
        one.changeVault("alt", "neu", ""); one.sync()
        wrong { two.changeVault("alt", "anders", "") }
        assertEquals(three, two.readable("neu")); assertEquals(0, two.pending.size)
    }

    /** Sealed by vault.py (linux/tests/test_change_vault.py writes the same form). */
    @Test
    fun theFormerKeyFromUbuntuFits() {
        val key = ByteArray(32) { it.toByte() }; val old = ByteArray(32) { (it + 100).toByte() }
        val vault = JSONObject("""{"frueher": [{"n": "xC8HVPCBRZHOfeZn", "c": "Mqdnhlo0Tk1o7oR9csfXjisTEsgVn4iLSEcR0y048N3G8hOqrhwdN8nFedI2cx7hTNhKIqoTwcexawr+cuw="}]}""")
        assertEquals(listOf(old.toList()), Vault.former(vault, key).map { it.toList() })
        assertEquals("Hallo", Vault.openBody(key, JSONObject("""{"n": "9adr3FjUE3Y0AIOH", "c": "8T3heqt3fDdCwOsfYuiIwS8WnjFLGwpQSAYxc9BYAQmwn4W0j+IOAPv/OHYqSg2s//xaJC9jtg=="}"""), vault).getJSONObject(0).getString("x"))
    }

    private fun SyncEngine.talksTo(url: String) = SyncEngine::class.java.getDeclaredField("api").apply { isAccessible = true }
        .let { field -> field.set(this, Api(url, (field.get(this) as Api).token)) }
    private fun SyncEngine.firstLines() = all("note").map { lines(it.id).first() }.sorted()
    private fun until(what: () -> Boolean): Boolean { val end = System.currentTimeMillis() + 10_000; while (!what() && System.currentTimeMillis() < end) Thread.sleep(20); return what() }
    private fun SyncEngine.hasEverything(secret: ByteArray, unsent: Int = 1) {
        assertTrue(secret.contentEquals(account!!.secret))
        assertEquals(listOf("Nur hier", "Übertragen"), firstLines()); assertEquals(unsent, unsent())
    }

    /** An empty server, or another account of the same name, deletes nothing here; when the data is back it goes on without signing in again. */
    @Test
    fun anEmptyServerDeletesNothing() {
        val (sync, account, phone) = account("erika")
        sync.note("Übertragen"); sync.sync()
        sync.unknownPause = 100
        val token = sync.inside<Api>("api").token
        sync.talksTo(empty.url)
        sync.note("Nur hier")
        sync.start()
        assertTrue("nicht erkannt", until { sync.stranger.value })
        Thread.sleep(500)
        sync.hasEverything(account.secret)
        sync.stop()

        // After a restart of the app: still there, with the key.
        val again = SyncEngine(phone)
        assertTrue(again.restore())
        again.talksTo(empty.url); again.unknownPause = 100
        again.hasEverything(account.secret)
        assertFalse(again.signInAgain()); assertTrue(again.stranger.value)

        // Somebody else takes the same name there.
        val other = E2E.Account.create()
        Api(empty.url).register(empty.invites[0], "erika", "Erika", other.auth, E2E.Identity.create().exportSealed(other), "fremd")
        again.askAgain()
        assertFalse(again.signInAgain()); assertTrue(again.stranger.value)
        try { again.pushOnce(); fail("in den fremden Account geladen") } catch (error: io.github.veritasx1.linotes.data.ApiException) { assertEquals(401, error.status) }
        again.hasEverything(account.secret)

        // The right data directory is back.
        again.talksTo(host.url)
        again.start()
        assertTrue(until { again.unsent() == 0 && !again.stranger.value })
        assertEquals(token, again.inside<Api>("api").token)
        again.stop()
        assertEquals(listOf("Nur hier", "Übertragen"), secondPhone("erika", account).firstLines())
    }

    /** Even the right key and name are not enough: id and public key have to be those of this account, or nothing is exchanged. */
    @Test
    fun anotherIdentityIsAStranger() {
        val (sync, account, _) = account("erika")
        sync.note("Übertragen"); sync.sync(); sync.note("Nur hier")
        // The same key on a server set up again: the sign-in works, the account there is a new one.
        Api(empty.url).register(empty.invites[0], "erika", "Erika", account.auth, E2E.Identity.create().exportSealed(account), "neu")
        sync.talksTo(empty.url)
        val token = sync.inside<Api>("api").token
        assertFalse(sync.signInAgain()); assertTrue(sync.stranger.value)
        assertEquals(token, sync.inside<Api>("api").token)
        sync.hasEverything(account.secret)
        // What is here may be the only copy: nothing is taken off the phone to save space.
        sync.setKeepDefault(Keep.SERVER)
        assertEquals(0, sync.evict())
        assertEquals(listOf("Nur hier", "Übertragen"), sync.firstLines())
        sync.stranger.value = false
        assertEquals(1, sync.evict())
    }

    /** An older backup on the server: it knows the account, not the sign-in of this phone. Syncing goes on by itself. No answer says nothing. */
    @Test
    fun anOlderBackupSignsInAgain() {
        val (sync, account, phone) = account("erika")
        sync.note("Übertragen"); sync.sync(); sync.note("Nur hier")
        val token = sync.inside<Api>("api").token
        Api(host.url, token).logout()
        sync.talksTo("http://127.0.0.1:1")
        assertFalse(sync.signInAgain()); assertFalse(sync.stranger.value)
        sync.talksTo(host.url)
        sync.start()
        assertTrue(until { sync.unsent() == 0 })
        sync.stop()
        assertFalse(sync.stranger.value)
        sync.hasEverything(account.secret, 0)
        val now = sync.inside<Api>("api").token
        assertTrue(now != token)
        val again = SyncEngine(phone)
        assertTrue(again.restore()); assertEquals(now, again.inside<Api>("api").token)
        again.pullOnce()
        // Only signing out on the phone itself cleans up.
        again.signOut()
        assertEquals(0, again.all("note").size); assertNull(again.account)
    }

    // ---------------------------------------------------------------- the server went back to an older backup (e7b89296)

    private fun settle(vararg phones: SyncEngine) = repeat(6) { for (one in phones) { one.pullOnce(); one.pushOnce() } }
    private fun SyncEngine.texts() = all("note").filter { !it.evicted }.map { lines(it.id).joinToString(" / ") }.sorted()
    private fun SyncEngine.write(id: String, text: String) = update(id) { it.put("body", body(text)) }
    private fun SyncEngine.quiet() {
        assertEquals(0, unsent())
        val known = inside<Any>("history").let { h -> h.javaClass.getDeclaredMethod("getEpochs").apply { isAccessible = true }.invoke(h) as List<*> }.map { it as String }
        val answer = inside<Api>("api").pull(inside("cursor"), 0, known, inside("cursor"))
        assertFalse(answer.toString(), answer.has("rewound")); assertEquals(0, answer.getJSONArray("objects").length())
    }

    @Test
    fun whatCameAfterTheBackupGoesOutAgain() {
        val (one, account, phone) = account("erika")
        val a = one.note("A alt"); val w = one.note("W gelöscht"); val x = one.note("X gelöscht"); one.note("Immer gleich"); settle(one)
        host.backup()
        one.write(a.id, "A neu"); one.note("B danach"); one.delete(w.id); one.delete(x.id); settle(one)
        one.note("C noch offen")
        host.restore()
        val two = secondPhone("erika", account)
        assertEquals(listOf("A alt", "Immer gleich", "W gelöscht", "X gelöscht"), two.texts())
        two.write(x.id, "X weitergeschrieben"); repeat(8) { two.note("D$it") }; settle(two)          // the numbers have caught up
        one.pushOnce()          // refused: it refers to what this server never had
        assertTrue(one.olderBackup.value)
        settle(one, two)
        val expected = (listOf("A neu", "B danach", "C noch offen", "Immer gleich", "X weitergeschrieben") + (0..7).map { "D$it" }).sorted()
        assertEquals(expected, one.texts()); assertEquals(expected, two.texts())
        one.quiet(); two.quiet()
        one.save(); assertEquals(expected, SyncEngine(phone).apply { assertTrue(restore()) }.also { it.pullOnce(); assertFalse(it.olderBackup.value) }.texts())
    }

    @Test
    fun bothWroteOnAfterTheBackup() {
        val (one, account, _) = account("erika")
        val a = one.note("A alt"); settle(one)
        host.backup()
        one.write(a.id, "A vom ersten"); settle(one)
        host.restore()
        val two = secondPhone("erika", account); two.write(a.id, "A vom zweiten"); settle(two)
        settle(one, two)
        for (phone in listOf(one, two)) { val text = phone.texts().joinToString("\n"); assertTrue(text, "A vom ersten" in text && "A vom zweiten" in text) }
        assertEquals(one.texts(), two.texts()); one.quiet(); two.quiet()
    }

    /** What was shared after the backup stays with the other person until its owner has sent it again; what was ended stays ended. */
    @Test
    fun sharedThingsAfterTheBackup() {
        val (erika, _, _) = account("erika"); val (max, _, _) = account("max"); settle(erika, max)
        val ended = erika.note("Beendet"); erika.setSharing(ended.id, listOf(max.userId)); settle(erika, max); assertNotNull(max.get(ended.id))
        host.backup()
        val note = erika.note("Geteilt"); erika.setSharing(note.id, listOf(max.userId)); erika.setSharing(ended.id, emptyList())
        settle(erika, max); assertNotNull(max.get(note.id)); assertNull(max.get(ended.id))
        erika.write(ended.id, "Nur noch Erika"); settle(erika)
        host.restore()
        max.write(note.id, "Geteilt, von Max"); settle(max)
        assertEquals(listOf("Geteilt, von Max"), max.texts().filter { "Geteilt" in it }); assertEquals(0, max.rejected().size)
        assertFalse(max.texts().any { "Nur noch Erika" in it })
        settle(erika); settle(max, erika)
        assertEquals(listOf("Geteilt, von Max"), max.texts()); assertEquals(listOf("Geteilt, von Max", "Nur noch Erika"), erika.texts())
        erika.quiet(); max.quiet()
    }

    /** The server still has an older text of the note. The picture is only on the phone that has no more than the title: it waits for the newer text. */
    @Test
    fun aPictureIsSentAgainWhenOnlyTheTitleIsHere() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account); val note = one.note("Bild"); settle(one, two)
        host.backup()
        val picture = ByteArray(20_000) { (it * 7).toByte() }; val reference = one.uploadFile(picture, null)
        one.update(note.id) { it.getJSONArray("body").put(JSONObject().put("t", "image").put("f", reference)) }; settle(one, two)
        one.setKeepDefault(Keep.SERVER); one.pushOnce(); one.evict(); assertTrue(one.get(note.id)!!.evicted)
        host.restore()
        settle(one); assertTrue(one.get(note.id)!!.evicted)          // the other phone has not been here yet
        settle(two); settle(one); settle(two)
        two.fetchNote(note.id); val sent = two.files(note.id).single().getString("f"); assertFalse(reference == sent)
        assertTrue(picture.contentEquals(two.fetchFile(sent, null)))
        assertTrue(one.get(note.id)!!.evicted); one.quiet(); two.quiet()
    }

    /** Only its title is here and the server does not have it: it is not sent without its text, and comes back from the device that has it. */
    @Test
    fun aTitleIsNotSentAsTheNote() {
        val (one, account, _) = account("erika"); val two = secondPhone("erika", account); settle(one, two)
        host.backup()
        val long = one.note("Titel", "Text")          // recent, or the other phone would have put its text away as well
        val picture = ByteArray(20_000) { (it * 7).toByte() }; val reference = one.uploadFile(picture, null)
        val withPicture = one.note("Bild"); one.update(withPicture.id) { it.getJSONArray("body").put(JSONObject().put("t", "image").put("f", reference)) }
        settle(one, two)
        one.setKeepDefault(Keep.SERVER); one.pushOnce(); one.evict(); assertTrue(one.get(long.id)!!.evicted)
        host.restore()
        settle(one); assertTrue(one.get(long.id)!!.evicted); assertEquals(0, one.evict())
        settle(two); settle(one)
        two.fetchNote(long.id); assertEquals(listOf("Titel", "Text"), two.lines(long.id)); one.fetchNote(long.id); assertEquals(listOf("Titel", "Text"), one.lines(long.id))
        val third = SyncEngine(Phone("erika-3")).apply { signIn(host.url, Api(host.url).login("erika", account.auth, "drittes"), account); syncNow() }
        third.fetchNote(withPicture.id)          // it keeps only titles as well, the setting is the account's
        assertTrue(picture.contentEquals(third.fetchFile(third.get(withPicture.id)!!.data.getJSONArray("body").getJSONObject(1).getString("f"), null)))
    }
}

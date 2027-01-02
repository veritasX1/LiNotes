package io.github.veritasx1.linotes

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.Api
import io.github.veritasx1.linotes.data.E2E
import io.github.veritasx1.linotes.data.Keep
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.data.User
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.net.ServerSocket
import kotlin.concurrent.thread

/** Card 32d99168: a pull decrypts only what changed and must end up exactly where decrypting everything would; what is written
 *  to the phone outside the lock is complete. Card 67a81d2c: cards follow the share of their board, only the owner shares.
 *  Twin of linux/tests/test_board_refresh.py. The server is a socket here that answers /api/sync with what the test puts in. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class BoardRefreshTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val sync = SyncEngine(context).apply { startLocal("Erika Mustermann") }
    private val answers = java.util.concurrent.LinkedBlockingQueue<JSONObject>()
    private val socket = ServerSocket(0)

    init {
        thread(isDaemon = true) {
            while (!socket.isClosed) try {
                socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader()
                    while (!input.readLine().isNullOrEmpty()) { }
                    val body = answers.take().toString().toByteArray()
                    client.getOutputStream().apply {
                        write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
                        write(body); flush()
                    }
                }
            } catch (_: java.io.IOException) { }
        }
    }

    @After
    fun close() = socket.close()

    private fun field(name: String) = SyncEngine::class.java.getDeclaredField(name).apply { isAccessible = true }
    @Suppress("UNCHECKED_CAST")
    private fun remote(engine: SyncEngine = sync) = field("remote").get(engine) as LinkedHashMap<String, JSONObject>
    @Suppress("UNCHECKED_CAST")
    private val pending get() = field("pending").get(sync) as ArrayList<JSONObject>
    @Suppress("UNCHECKED_CAST")
    private val plain get() = field("plain").get(sync) as LinkedHashMap<String, SyncObject>

    private fun shown() = plain.values.map { listOf(it.id, it.kind, it.share, it.owner, it.data.toString(), it.deleted, it.version).toString() }.sorted()

    /** Everything made so far is on the server. */
    private fun allSent() {
        val asRemote = SyncEngine::class.java.getDeclaredMethod("pendingAsRemote", JSONObject::class.java).apply { isAccessible = true }
        for (change in pending.toList()) remote()[change.getString("id")] = (asRemote.invoke(sync, change) as JSONObject).put("version", 1)
        pending.clear()
        SyncEngine::class.java.getDeclaredMethod("rebuild").apply { isAccessible = true }.invoke(sync)
    }

    private fun changed(id: String, title: String): JSONObject {
        val obj = sync.get(id)!!
        val data = JSONObject(obj.data.toString()).put("title", title)
        val sealed = SyncEngine::class.java.getDeclaredMethod("encrypt", SyncObject::class.java).apply { isAccessible = true }
            .invoke(sync, SyncObject(id, obj.kind, obj.share, obj.owner, data, false, 2, obj.updated, obj.updatedBy)) as JSONObject
        return JSONObject(remote().getValue(id).toString()).put("data", sealed).put("version", 2)
    }

    /** One pull with these objects; afterwards everything decrypted anew has to look the same. */
    private fun pull(vararg objects: JSONObject, shares: List<String> = emptyList()) {
        answers.add(JSONObject().put("objects", JSONArray(objects.toList())).put("shares", JSONArray(shares)).put("cursor", 5))
        sync.pullOnce()
        val short = shown()
        SyncEngine::class.java.getDeclaredMethod("rebuild").apply { isAccessible = true }.invoke(sync)
        assertEquals(short, shown())
    }

    private fun board() {
        sync.put("board", JSONObject().put("name", "Muster"), id = "b")
        sync.put("column", JSONObject().put("board", "b").put("name", "Offen"), id = "s")
        for (n in 0 until 10) sync.put("card", JSONObject().put("board", "b").put("column", "s").put("title", "Karte $n"), id = "k$n")
        allSent()
        field("api").set(sync, Api("http://127.0.0.1:${socket.localPort}", "x"))
    }

    @Test
    fun aPullTouchesOnlyWhatChanged() {
        board()
        val kept = plain["k2"]
        answers.add(JSONObject().put("objects", JSONArray().put(changed("k1", "Vom Server"))).put("shares", JSONArray()).put("cursor", 4))
        sync.pullOnce()
        assertEquals("Vom Server", sync.get("k1")!!.data.getString("title"))
        assertSame("nothing else was touched", kept, plain["k2"])

        val theirs = changed("k2", "Dort geändert")
        sync.update("k2") { it.put("title", "Hier geändert") }
        pull(theirs)
        assertEquals("not sent yet, so mine stays", "Hier geändert", sync.get("k2")!!.data.getString("title"))

        pull(JSONObject(remote().getValue("k3").toString()).put("deleted", true).put("data", JSONObject()))
        assertNull(sync.get("k3"))
        pull(JSONObject(remote().getValue("k8").toString()).put("share", "unbekannt"))
        assertNull("no key", sync.get("k8"))
        pull(JSONObject(remote().getValue("k7").toString()).put("share", "fort").put("owner", 2))
        assertNull("a share I am not in", sync.get("k7")); assertFalse("k7" in remote())
    }

    @Test
    fun aShareOpensAndClosesItsCards() {
        board()
        field("users").set(sync, sync.users + User(2, "max", "Max", E2E.Identity.create().public))
        val share = sync.setSharing("b", listOf(2))!!
        allSent()
        val objects = remote().values.map { JSONObject(it.toString()) }
        val (keys, rest) = objects.partition { it.getString("kind") == "share" }
        // the cards come first, their share only with the next pull
        remote().clear(); plain.clear(); (field("shareKeys").get(sync) as HashMap<*, *>).clear()
        pull(*rest.toTypedArray(), shares = listOf(share))
        assertNull(sync.get("k1"))
        pull(*keys.toTypedArray(), shares = listOf(share))
        assertEquals(share, sync.get("k1")!!.share)
        assertEquals("Karte 1", sync.get("k1")!!.data.getString("title"))
    }

    @Test
    fun whatIsWrittenCanBeReadAgain() {
        board()
        sync.put("card", JSONObject().put("board", "b").put("title", "Wartet \"noch\"\n"), id = "neu")
        pull(changed("k1", "Vom Server"))
        val again = SyncEngine(context)
        assertEquals(remote().mapValues { it.value.toString() }, remote(again).mapValues { it.value.toString() })
        @Suppress("UNCHECKED_CAST")
        assertEquals(pending.map { it.toString() }, (field("pending").get(again) as ArrayList<JSONObject>).map { it.toString() })
        assertEquals(sync.userId, again.userId)
        assertEquals(5L, field("cursor").get(again))
    }

    /** Many changes while it is being written: no deadlock, no broken file. */
    @Test(timeout = 60_000)
    fun writingWhileThingsChange() {
        board()
        val failed = java.util.concurrent.ConcurrentLinkedQueue<Throwable>()
        val writers = List(3) { thread { try { repeat(60) { sync.save() } } catch (error: Throwable) { failed.add(error) } } }
        val changing = thread { try { repeat(300) { n -> sync.update("k${n % 10}") { it.put("title", "Stand $n") } } } catch (error: Throwable) { failed.add(error) } }
        (writers + changing).forEach { it.join() }
        assertTrue(failed.toString(), failed.isEmpty())
        sync.save()
        assertEquals(remote().keys, remote(SyncEngine(context)).keys)
    }

    @Test
    fun evictingLeavesTheOldObjectAlone() {
        val body = JSONArray().put(JSONObject().put("t", "title").put("x", "Einkauf")).put(JSONObject().put("t", "body").put("x", "Milch"))
        sync.put("note", JSONObject().put("keep", Keep.SERVER).put("body", body), id = "n")
        allSent()
        field("server").set(sync, "http://127.0.0.1:1")
        val old = remote().getValue("n")
        assertEquals(1, sync.evict())
        assertTrue("save() may still be writing it", old.getJSONObject("data").has("b"))
        assertFalse(remote().getValue("n").getJSONObject("data").has("b"))
        assertTrue(sync.get("n")!!.evicted)
        assertEquals("Einkauf", sync.get("n")!!.data.getString("title"))
    }

    @Test
    fun cardsFollowTheirBoardAndOnlyTheOwnerShares() {
        board()
        field("users").set(sync, sync.users + User(2, "max", "Max", E2E.Identity.create().public))
        val share = sync.setSharing("b", listOf(2))!!
        // one of my cards stayed behind, one of Max's too
        for ((id, owner) in listOf("k1" to sync.userId, "k2" to 2)) plain[id] = plain.getValue(id).let { SyncObject(it.id, it.kind, null, owner, it.data, false, it.version, it.updated, owner) }
        assertTrue(sync.followMovedShares())
        assertEquals(share, sync.get("k1")!!.share)
        assertNull("not mine to move", sync.get("k2")!!.share)
        assertFalse(sync.followMovedShares())

        plain["b"] = plain.getValue("b").let { SyncObject(it.id, it.kind, it.share, 2, it.data, false, it.version, it.updated, 2) }
        val refused = try { sync.setSharing("b", listOf(2)); null } catch (error: IllegalStateException) { error }
        assertNotNull(refused)
        assertTrue(refused!!.message!!, "Max" in refused.message!!)
    }
}

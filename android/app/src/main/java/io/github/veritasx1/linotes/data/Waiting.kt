package io.github.veritasx1.linotes.data

import io.github.veritasx1.linotes.i18n.tr
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.util.UUID

/** What was attached and is not in its note or card yet (cards 11b3c85b, ee856e8b): a recording or a photo from the camera exists nowhere else.
 *  It lies here encrypted, with where it belongs, until the server has it and the note that names it is on the disk. */
class Waiting(private val folder: File, private val sync: SyncEngine) {
    /** [to]: the note or card; [list]: "" for a note, "files" or "evidence" for a card. */
    class Item(val name: String, internal val about: JSONObject) {
        val title: String get() = about.optString("title")
        val to: String get() = about.optString("to")
        val list: String get() = about.optString("list")
        val mime: String get() = about.optString("mime")
    }

    private val items = LinkedHashMap<String, Item>()
    private var read = false
    private val going = HashSet<String>()
    /** The server does not take them: not again before the next start. */
    private val refused = HashSet<String>()

    private fun items(): LinkedHashMap<String, Item> {
        if (read) return items
        val key = sync.keyFor(null) ?: return items
        val files = folder.listFiles().orEmpty()
        val found = files.filter { it.name.endsWith(ABOUT) }.mapNotNull { file ->
            val name = file.name.removeSuffix(ABOUT)
            try { Item(name, JSONObject(E2E.openBytes(key, file.readBytes(), file.name).decodeToString())) } catch (error: Exception) { null }
        }
        for (item in found.sortedBy { it.about.optDouble("at") }) items[item.name] = item
        // Broken off while it was being written: the file it came from was still there then.
        for (file in files) if (file.name.endsWith(NEW) || !file.name.endsWith(ABOUT) && !File(folder, file.name + ABOUT).exists()) file.delete()
        read = true
        return items
    }

    fun all(): List<Item> = synchronized(items) { items().values.toList() }
    fun of(to: String, list: String): List<Item> = all().filter { it.to == to && it.list == list }

    fun content(item: Item): ByteArray? = try {
        sync.keyFor(null)?.let { E2E.openBytes(it, File(folder, item.name).readBytes(), item.name) }
    } catch (error: IOException) { null } catch (error: E2E.CryptoError) { null }

    /** On the disk when this returns; throws if there is no room. [block]: what goes into the note or card, without the place of the file. */
    fun keep(title: String, mime: String, to: String, list: String, block: JSONObject, content: ByteArray): Item {
        val key = sync.keyFor(null) ?: throw E2E.CryptoError("no key")
        val item = Item(UUID.randomUUID().toString().replace("-", ""), JSONObject().put("title", title).put("mime", mime).put("to", to)
            .put("list", list).put("block", block).put("at", Model.now()))
        synchronized(items) {
            items()
            try { write(item.name, E2E.sealBytes(key, content, item.name)); note(item) } catch (error: IOException) { delete(item); throw error }
            items[item.name] = item
        }
        sync.bump()
        return item
    }

    private fun note(item: Item) {
        val key = sync.keyFor(null) ?: throw E2E.CryptoError("no key")
        write(item.name + ABOUT, E2E.sealBytes(key, item.about.toString().toByteArray(), item.name + ABOUT))
    }

    private fun write(name: String, content: ByteArray) {
        folder.mkdirs()
        val new = File(folder, name + NEW)
        try {
            FileOutputStream(new).use { it.write(content); it.fd.sync() }
            if (!new.renameTo(File(folder, name))) throw IOException("not renamed")
        } finally { new.delete() }
    }

    private fun delete(item: Item) { File(folder, item.name + ABOUT).delete(); File(folder, item.name).delete() }

    /** The person does not want it any more, or it is where it belongs. */
    fun remove(item: Item) {
        synchronized(items) { items.remove(item.name); delete(item) }
        sync.bump()
    }

    fun forget() = synchronized(items) { items.clear(); read = false; refused.clear(); folder.deleteRecursively() }

    /** To the server and into its note or card. [place]: the open editor may put it where the cursor is; what it says does not matter, looked
     *  at is the note. Blocking; throws if it did not work, then it stays here. */
    fun send(item: Item, progress: ((Long, Long) -> Unit)? = null, place: (String) -> Unit = {}) {
        synchronized(items) { if (item.name !in items() || !going.add(item.name)) return }
        try {
            repeat(3) {
                if (settled(item)) return
                val share = target(item).share.orEmpty()
                // Moved to another folder since: nobody there could open it.
                if (item.about.optString("share") != share) item.about.remove("f")
                if (!item.about.has("f")) {
                    val content = content(item) ?: throw NotDone(tr("„{name}“ ließ sich nicht lesen.", "name" to item.title))
                    val reference = sync.uploadFile(content, share.ifEmpty { null }, item.name, progress)
                    item.about.put("f", reference).put("share", share)
                    try { note(item) } catch (error: IOException) { }          // at worst it goes up a second time
                }
                if (it == 0) place(item.about.getString("f"))
                insert(item, share)
            }
            settled(item)
        } catch (error: ApiException) {
            if (error.status in 400..499 && error.status !in setOf(401, 408, 429)) synchronized(items) { refused.add(item.name) }
            throw error
        } finally { synchronized(items) { going.remove(item.name) } }
    }

    /** Everything that waits. False if there is no connection. */
    fun sendAll(): Boolean {
        for (item in all()) {
            if (synchronized(items) { item.name in refused || item.name in going }) continue
            try { send(item) } catch (error: ApiException) { if (synchronized(items) { item.name !in refused }) return false } catch (error: Exception) { }
        }
        return true
    }

    private fun there(item: Item, data: JSONObject): Boolean {
        val list = data.optJSONArray(item.list.ifEmpty { "body" }) ?: return false
        return (0 until list.length()).any { list.optJSONObject(it)?.optString("f").orEmpty().endsWith(":" + item.name) }
    }

    /** In its note, and the note is on the disk: only now it may go. */
    private fun settled(item: Item): Boolean {
        val now = sync.get(item.to) ?: return false
        if (!there(item, now.data)) return false
        try { sync.save() } catch (error: IOException) { return true }          // in the note, but no room: it stays here and is looked at again
        remove(item)
        return true
    }

    private fun insert(item: Item, share: String) {
        sync.update(item.to) { data ->
            if (data.has("enc") || there(item, data) || sync.get(item.to)?.share.orEmpty() != share) return@update
            val key = item.list.ifEmpty { "body" }
            val list = data.optJSONArray(key) ?: JSONArray()
            list.put(JSONObject(item.about.getJSONObject("block").toString()).put("f", item.about.getString("f")))
            data.put(key, list)
            if (item.list.isEmpty()) data.put("modified", Model.now())
        }
    }

    /** Where it goes. Is the note gone or locked by now (a locked one takes no files), it gets a note of its own. */
    private fun target(item: Item): SyncObject {
        val now = sync.get(item.to)
        if (now != null && !Model.isLocked(now)) return if (now.evicted) sync.complete(now) else now
        if (!sync.isComplete) throw OfflineException("not everything is here yet")          // perhaps it only has not come yet
        val block = item.about.getJSONObject("block")
        if (item.list.isNotEmpty()) { block.put("t", "file"); for (key in listOf("h", "at", "by")) block.remove(key) }
        item.about.put("to", UUID.randomUUID().toString().replace("-", "")).put("list", "").remove("f")
        note(item)
        val moment = Model.now()
        return sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("created", moment).put("modified", moment)
            .put("body", JSONArray().put(JSONObject().put("t", "title").put("x", item.title))), null, item.to)
    }

    private companion object { const val ABOUT = ".about"; const val NEW = ".new" }
}

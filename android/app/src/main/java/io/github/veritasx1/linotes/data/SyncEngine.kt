package io.github.veritasx1.linotes.data

import io.github.veritasx1.linotes.i18n.tr

import android.content.Context
import android.os.Build
import android.os.SystemClock
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/** A decrypted object as the screens see it. */
class SyncObject(
    val id: String,
    val kind: String,
    val share: String?,
    val owner: Int,
    val data: JSONObject,
    val deleted: Boolean,
    val version: Long,
    val updated: Double,
    val updatedBy: Int,
) {
    /** "shared" if the object belongs to a share, else "private". */
    val space: String get() = if (share != null) "shared" else "private"
    val evicted: Boolean get() = data.optBoolean("evicted")

    fun withVersion(newVersion: Long) = SyncObject(id, kind, share, owner, data, deleted, newVersion, updated, updatedBy)
}

data class User(val id: Int, val username: String, val name: String, val identity: String)

/** How long a note's content stays on this phone (see docs/SECURITY.md). */
object Keep {
    const val ALWAYS = "always"
    const val SERVER = "server"
    val choices = listOf(ALWAYS to tr("Immer"), "90" to tr("90 Tage"), "30" to tr("30 Tage"), "7" to tr("7 Tage"), SERVER to tr("Nur auf dem Server"))
    const val DEFAULT = "90"
    fun label(value: String) = choices.firstOrNull { it.first == value }?.second ?: tr("90 Tage")
}

/**
 * Offline-first, end-to-end encrypted sync (protocol v2), the Android twin
 * of linux/linotes/sync.py. The server copy of every object (encrypted) is
 * kept in state.json; decrypted objects live only in memory. Local edits
 * are encrypted when queued. Shares carry the keys that let others read.
 */
/** Same steps as linux/linotes/textsize.py. */
val TEXT_SIZES = listOf(0.85f to tr("Klein"), 1.0f to tr("Normal"), 1.15f to tr("Groß"), 1.3f to tr("Sehr groß"), 1.5f to tr("Riesig"))

/** Something was not done, for a reason the person can read. */
class NotDone(message: String, cause: Throwable? = null) : IllegalStateException(message, cause)

class SyncEngine(private val context: Context) {
    companion object {
        /** Preferences: the file the camera app writes into right now, and where the photo goes. */
        const val CAMERA_FILE = "cameraFile"; const val CAMERA_PLACE = "cameraPlace"
        /** One request carries at most this much (the server takes 26 MB; a single object may have 8 MB). */
        private const val BATCH_BYTES = 8 * 1024 * 1024
        /** Fields of a waiting change that stay on this phone. */
        private val CONTAINERS = setOf("board", "column", "list")
        private val LOCAL_FIELDS = listOf("updated", "ancestor", "rejected", "sent")
        /** Kinds for which the server is asked to report every change made meanwhile, also my own from another device (card
         *  bb77f3d7). Not the notes password: two of them cannot be combined. */
        /** What [uiPrefs] holds of the account; the rest are choices for this device (text size, gallery …). */
        private val OF_THE_ACCOUNT = listOf("seen-notes", "mentions-seen", "activity-since", "lists-seen", "files_checked", CAMERA_FILE, CAMERA_PLACE)
        private val STRICT_KINDS = setOf("note", "card", "item", "column", "list", "board", "folder", "plan", "settings", "contacts")
        /** Fields with text someone wrote by hand – worth a copy when the original is out of reach. */
        private val TEXT_FIELDS = mapOf("card" to listOf("title", "notes", "impact", "verification"), "item" to listOf("text"),
            "list" to listOf("name"), "board" to listOf("name"), "folder" to listOf("name"), "column" to listOf("name"), "plan" to listOf("name"))

        /** User id while LiNotes is used without a server. */
        const val LOCAL_USER = -1
    }

    private val store = StateFile(context.filesDir)
    val attachments = Attachments(context.cacheDir) { keyFor(null) }
    /** What was attached and is not in its note yet. */
    val waiting = Waiting(File(context.filesDir, "waiting"), this)
    private val credentials = TokenStore(context)
    private val openedPrefs = context.getSharedPreferences("opened", Context.MODE_PRIVATE)
    private val uiPrefs = context.getSharedPreferences("ui", Context.MODE_PRIVATE)

    /** When the shopping lists were last looked at (for the badge on the tab). */
    var listsSeen: Double
        get() = uiPrefs.getLong("lists-seen", 0) / 1000.0
        set(value) = uiPrefs.edit().putLong("lists-seen", (value * 1000).toLong()).apply()

    /** Text size of notes (index into [TEXT_SIZES]), per device like on Ubuntu. Adds to the
     *  font size of the system (Android settings). */
    var textSize: Int
        get() = uiPrefs.getInt("text-size", 1).coerceIn(0, TEXT_SIZES.lastIndex)
        set(value) = uiPrefs.edit().putInt("text-size", value.coerceIn(0, TEXT_SIZES.lastIndex)).apply()

    /** How many @-mentions of me each shared note had when last looked at (notify only new ones). */
    var mentionsSeen: org.json.JSONObject
        get() = try { org.json.JSONObject(uiPrefs.getString("mentions-seen", "{}") ?: "{}") } catch (error: Exception) { org.json.JSONObject() }
        set(value) = uiPrefs.edit().putString("mentions-seen", value.toString()).apply()

    /** Justified text and hyphenation in notes – a choice per device like the text size. */
    var justify: Boolean
        get() = uiPrefs.getBoolean("justify", false)
        set(value) = uiPrefs.edit().putBoolean("justify", value).apply()
    var hyphenate: Boolean
        get() = uiPrefs.getBoolean("hyphenate", false)
        set(value) = uiPrefs.edit().putBoolean("hyphenate", value).apply()
    /** Link previews fetch the page, the site then sees this phone's address – off unless switched on. */
    var linkPreviews: Boolean
        get() = uiPrefs.getBoolean("link_previews", false)
        set(value) = uiPrefs.edit().putBoolean("link_previews", value).apply()

    /** Notes as a gallery (like Apple's "View as Gallery") – a choice per device, as on Ubuntu. */
    var noteGallery: Boolean
        get() = uiPrefs.getBoolean("note-gallery", false)
        set(value) = uiPrefs.edit().putBoolean("note-gallery", value).apply()

    /** Open entries someone else added or changed since the lists were last looked at. */
    fun newListItems(): Int {
        val seen = listsSeen
        return all("item").count { !it.data.optBoolean("done") && it.updatedBy != 0 && it.updatedBy != userId && it.updated > seen }
    }
    private val lock = Any()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var jobs: List<Job> = emptyList()
    private val wake = Channel<Unit>(Channel.CONFLATED)

    var server = ""
        private set
    var user: User? = null
        private set
    var users: List<User> = emptyList()
        private set
    private var cursor = 0L

    /** What is known of the server's history (card e7b89296): its starts, the shares an older backup does not have until their owner sends them
     *  again, and the objects whose files still have to be looked after. Of a note with only its title here the files wait until another device
     *  has sent its text: [filesLater] has when that note was written, what the server has must be newer. */
    private data class History(val epochs: List<String> = emptyList(), val lostShares: Set<String> = emptySet(), val filesAgain: Set<String> = emptySet(),
                               val filesLater: Map<String, Double> = emptyMap()) {
        fun json() = JSONObject().put("epochs", JSONArray(epochs)).put("lost_shares", JSONArray(lostShares.toList())).put("files_again", JSONArray(filesAgain.toList()))
            .put("files_later", JSONObject(filesLater))
        companion object {
            fun of(json: JSONObject?): History {
                fun list(name: String) = json?.optJSONArray(name)?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
                return History(list("epochs"), list("lost_shares").toSet(), list("files_again").toSet(),
                    json?.optJSONObject("files_later")?.let { later -> later.keys().asSequence().associateWith { later.optDouble(it, 0.0) } }.orEmpty())
            }
        }
    }
    private var history = History()
    /** The server went back to an older backup: said once. */
    val olderBackup = MutableStateFlow(false)
    private val remote = LinkedHashMap<String, JSONObject>()

    /** Boards, columns and lists deleted since the start, here or elsewhere: version of the deletion and what they were. Something in
     *  them may still turn out to be written on, also much later (card e83048c3). */
    private val fallen = HashMap<String, Pair<Long, SyncObject>>()
    private val pending = ArrayList<JSONObject>()
    private var identitySealed: JSONObject? = null

    private val plain = LinkedHashMap<String, SyncObject>()
    private val shareKeys = HashMap<String, ByteArray>()
    var account: E2E.Account? = null
        private set
    var identity: E2E.Identity? = null
        private set
    var api: Api? = null
        private set
    var openNote: String? = null
    private val seenChannels = HashSet<String>()

    val revision = MutableStateFlow(0L)
    val online = MutableStateFlow(false)
    /** The server does not accept the sign-in of this device. Nothing is deleted for that, see [signInAgain]. */
    val stranger = MutableStateFlow(false)
    var strangerTold = false          // the window about it came by itself
    val requests = MutableSharedFlow<JSONObject>(extraBufferCapacity = 8)

    /** OLDER or DAMAGED once a file could not be read, until the person has seen it (card a8302e6f). */
    val damage = MutableStateFlow<String?>(null)
    /** How many changes the server refused; they are kept here (card 8c843b1c). */
    val rejectedCount = MutableStateFlow(0)

    init {
        load()
        // Signed out with an earlier version: its pictures are still there, readable.
        // Not if there is no account because the file is damaged: it may be all that is left to read.
        if (user == null && store.damaged.isEmpty()) {
            attachments.forget(); waiting.forget()
            forgetTraces()          // and what it had left of the account (card 72d425ec)
            if (server.isNotEmpty() || users.isNotEmpty() || remote.isNotEmpty()) {
                synchronized(lock) { server = ""; users = emptyList(); remote.clear(); fallen.clear(); pending.clear(); cursor = 0; history = History(); identitySealed = null }
                try { save(); synchronized(store) { store.forget() } } catch (error: java.io.IOException) { }      // the next start tries again
            }
        } else attachments.tidy(keep = uiPrefs.getString(CAMERA_FILE, null))
    }

    // ================================================================
    // PERSISTENCE
    // ================================================================

    private fun load() {
        val found = store.load { json ->
            // Read as a whole first: a file that breaks off in the middle must not leave half of it behind.
            val newUser = json.optJSONObject("user")?.let { userFrom(it) }
            val newUsers = json.optJSONArray("users")?.let { a -> (0 until a.length()).map { userFrom(a.getJSONObject(it)) } } ?: emptyList()
            val objects = json.optJSONObject("remote")?.let { map -> map.keys().asSequence().map { it to map.getJSONObject(it) }.toList() } ?: emptyList()
            val waiting = json.optJSONArray("pending")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } } ?: emptyList()
            for (item in objects.map { it.second } + waiting) { item.getString("id"); item.getString("kind") }      // not an object of ours: the whole file is damaged (card f57be3f1)
            server = json.optString("server"); user = newUser; users = newUsers
            cursor = json.optLong("cursor"); identitySealed = json.optJSONObject("identity")
            remote.putAll(objects); pending.addAll(waiting); spare = json.optJSONObject("spare") ?: JSONObject()
            history = History.of(json.optJSONObject("history"))
        }
        if (found == StateFile.Found.OLDER || found == StateFile.Found.DAMAGED) uiPrefs.edit().putString("damage", found.name).apply()
        damage.value = uiPrefs.getString("damage", null)
        countRejected()
    }

    val damagedFile: File? get() = store.damaged.lastOrNull()
    fun damageSeen() { uiPrefs.edit().remove("damage").apply(); damage.value = null }

    /** While [connectLocal] works: what is on the disk stays as it was until all of it is there. */
    private var held = false

    /** Under the lock only a shallow copy is taken (remote objects are replaced as a whole, never changed inside); they are
     *  written one by one outside it, so the screens do not wait for the whole file (card 32d99168). Twin of sync.py. */
    internal fun save() = synchronized(store) {
        if (held) return@synchronized
        val stored: List<Pair<String, JSONObject>>
        val head = synchronized(lock) {
            stored = remote.map { it.key to it.value }
            JSONObject()
                .put("server", server)
                .put("user", user?.let { userJson(it) })
                .put("users", JSONArray(users.map { userJson(it) }))
                .put("cursor", cursor)
                .put("identity", identitySealed)
                .put("pending", JSONArray(pending)).put("spare", spare).put("history", history.json())
                .toString()
        }
        store.save { out ->
            out.write(head.dropLast(1))
            out.write(",\"remote\":{")
            stored.forEachIndexed { index, (id, item) ->
                if (index > 0) out.write(",")
                out.write(JSONObject.quote(id)); out.write(":"); out.write(item.toString())
            }
            out.write("}}")
        }
    }

    /** True while the last attempt to write failed (storage full). */
    val unsaved = MutableStateFlow(false)

    /** No room is no reason to forget what comes after: it is said, and tried again until it worked. */
    private fun saveOrTell() { try { save() } catch (error: java.io.IOException) { unsaved.value = true; persistSoon() } }

    /** How many changes and files are only on this phone, or can be opened only here ([keepSpare]). */
    fun unsent(): Int = if (isLocal) 0 else synchronized(lock) { (pending.map { it.getString("id") } + spares().keys).toSet().size } + waiting.all().size

    private var saveJob: Job? = null
    private fun persistSoon() {
        saveJob?.cancel()
        saveJob = scope.launch {
            delay(400)
            var wait = 2_000L
            while (true) {
                try { save(); unsaved.value = false; return@launch } catch (error: java.io.IOException) { unsaved.value = true }
                delay(wait); wait = (wait * 2).coerceAtMost(60_000)
            }
        }
    }

    private fun userFrom(json: JSONObject) = User(json.optInt("id"), json.optString("username"), json.optString("name"), json.optString("identity"))
    private fun userJson(user: User) = JSONObject().put("id", user.id).put("username", user.username).put("name", user.name).put("identity", user.identity)

    // ================================================================
    // ACCOUNT
    // ================================================================

    val deviceName: String get() = tr("Android ({MANUFACTURER} {MODEL})", "MANUFACTURER" to Build.MANUFACTURER, "MODEL" to Build.MODEL)
    val userId: Int get() = user?.id ?: 0

    fun restore(): Boolean {
        val current = user ?: return false
        return try {
            // Two of them only if connectLocal was interrupted: the one that belongs to what is on the disk counts.
            val kept = listOfNotNull(credentials.load(), credentials.load(next = true)).map { JSONObject(it) }
            val json = kept.firstOrNull { it.optInt("user", current.id) == current.id } ?: return false
            api = if (server.isEmpty()) null else Api(server, json.getString("token"))
            account = E2E.Account(E2E.unb64(json.getString("secret")))
            identitySealed?.let { identity = E2E.Identity.fromSealed(account!!, it) }
            rebuild()
            forgetSeenText()
            scope.launch { attachments.sealOld() }
            current.id != 0
        } catch (error: Exception) {
            false
        }
    }

    fun signIn(serverUrl: String, response: JSONObject, newAccount: E2E.Account) {
        val before = server to user?.id
        val sealed = adopt(serverUrl, response, newAccount)
        credentials.save(sealed)
        save()
        if (before.second != null && before != server to user?.id) {       // nothing of another account stays behind. No account at all: what is there was left by damage, see [load]
            synchronized(store) { store.forget() }
            attachments.forget()
        }
        bump()
    }

    /** Signed in, in memory only. Returns what the [TokenStore] has to keep. */
    private fun adopt(serverUrl: String, response: JSONObject, newAccount: E2E.Account): String {
        val newUser = userFrom(response.getJSONObject("user"))
        synchronized(lock) {
            if (serverUrl.trimEnd('/') != server || (user != null && user?.id != newUser.id)) {
                remote.clear(); fallen.clear(); pending.clear(); cursor = 0; history = History()
            }
            server = serverUrl.trimEnd('/')
            user = newUser
            response.optJSONArray("users")?.let { a -> users = (0 until a.length()).map { userFrom(a.getJSONObject(it)) } }
            identitySealed = response.getJSONObject("identity")
            api = Api(server, response.getString("token"))
        }
        val token = response.getString("token")
        account = newAccount
        identity = E2E.Identity.fromSealed(newAccount, identitySealed!!)
        stranger.value = false
        rebuild()
        return kept(newUser.id, token, newAccount)
    }

    private fun kept(uid: Int, token: String, of: E2E.Account) =
        JSONObject().put("user", uid).put("token", token).put("secret", E2E.b64(of.secret)).toString()

    // ================================================================
    // WITHOUT A SERVER (everything stays on this device)
    // ================================================================

    /** True while LiNotes is used without a server. */
    /** Everything the server has for me has been here at least once. */
    val isComplete: Boolean get() = isLocal || cursor > 0
    val isLocal: Boolean get() = user != null && server.isEmpty()

    private val localFiles = File(context.filesDir, "local-files")

    fun startLocal(name: String) {
        val newAccount = E2E.Account.create()
        val newIdentity = E2E.Identity.create()
        val me = User(LOCAL_USER, "", name.ifBlank { tr("Ich") }, newIdentity.public)
        synchronized(lock) {
            remote.clear(); fallen.clear(); pending.clear(); cursor = 0; history = History()
            server = ""
            user = me
            users = listOf(me)
            identitySealed = newIdentity.exportSealed(newAccount)
        }
        credentials.save(kept(LOCAL_USER, "", newAccount))
        api = null
        account = newAccount
        identity = newIdentity
        stranger.value = false
        rebuild()
        save()
        bump()
    }

    class VaultConflict : Exception("vault conflict")

    /**
     * Move everything made without a server into a server account (a new one,
     * or an existing one reached by linking or with the key file). Blocking.
     * Throws VaultConflict (before changing anything) if both have a notes password.
     */
    fun connectLocal(serverUrl: String, response: JSONObject, newAccount: E2E.Account) {
        val oldAccount = account ?: throw IllegalStateException("not local")
        val uid = response.getJSONObject("user").getInt("id")
        val temp = Api(serverUrl.trimEnd('/'), response.getString("token"))
        val local = synchronized(lock) { plain.values.filter { !it.deleted }.toList() }
        val hasLocalVault = local.any { it.kind == "vault" } && local.any { it.kind == "note" && it.data.has("enc") }
        val onServer = { id: String -> try { temp.getObject(id); true } catch (error: ApiException) {
            if (error.status != 404) throw error        // not reachable is not "there is none"
            false
        } }
        if (hasLocalVault && onServer("vault-$uid")) throw VaultConflict()
        // Pictures: re-encrypt with the account key and upload.
        val mapping = HashMap<String, String>()
        localFiles.listFiles()?.forEach { file ->
            val content = E2E.openBytes(oldAccount.privateKey, file.readBytes(), file.name)
            val fileId = temp.upload(E2E.sealBytes(newAccount.privateKey, content, file.name), null)
            mapping["local:${file.name}"] = "$fileId:${file.name}"
        }
        // What the account already has must be known, or it would be overwritten.
        val answers = ArrayList<JSONObject>()
        do answers.add(temp.pull(answers.lastOrNull()?.optLong("cursor") ?: 0)) while (answers.last().optBoolean("more"))
        // The network is done. From here on in memory only, and the disk changes once, at the end: whatever stops this in
        // between, LiNotes is without a server as before, with everything in it (card 8c843b1c).
        val before = Before()
        credentials.save(kept(userId, "", oldAccount))
        held = true
        try {
            val sealed = synchronized(lock) {
                // Read again: somebody may have gone on writing while the pictures were on their way.
                val now = plain.values.filter { !it.deleted }.toList()
                for (obj in now) mapping[obj.id] = remapId(obj.id, uid)
                val token = adopt(serverUrl, response, newAccount)
                for (answer in answers) takeAnswer(answer)
                val containers = setOf("folder", "list", "board", "column", "settings", "contacts", "vault")
                for (obj in now) {
                    val newId = mapping.getValue(obj.id)
                    // An existing account keeps its own default folder, list and board.
                    if (newId != obj.id && obj.kind in containers && exists(newId)) continue
                    put(obj.kind, remapData(obj.data, mapping, uid) as JSONObject, null, newId)
                }
                token
            }
            credentials.save(sealed, next = true)
            held = false
            save()
        } catch (error: Exception) {
            held = false
            before.again()
            throw error
        }
        credentials.nextCounts()
        synchronized(store) { store.forget() }      // encrypted with the key of before
        localFiles.listFiles()?.forEach { if ("local:${it.name}" in mapping) it.delete() }
    }

    /** Everything as it is now, to go back to. */
    private inner class Before {
        private val now = synchronized(lock) { listOf(ArrayList(remote.entries.map { it.key to it.value }), ArrayList(pending.map { it.toString() })) }
        private val server = this@SyncEngine.server; private val user = this@SyncEngine.user; private val users = this@SyncEngine.users
        private val cursor = this@SyncEngine.cursor; private val history = this@SyncEngine.history; private val sealed = identitySealed
        private val account = this@SyncEngine.account; private val identity = this@SyncEngine.identity; private val api = this@SyncEngine.api

        @Suppress("UNCHECKED_CAST")
        fun again() {
            synchronized(lock) {
                remote.clear(); fallen.clear(); (now[0] as List<Pair<String, JSONObject>>).forEach { remote[it.first] = it.second }
                pending.clear(); (now[1] as List<String>).forEach { pending.add(JSONObject(it)) }
                this@SyncEngine.server = server; this@SyncEngine.user = user; this@SyncEngine.users = users
                this@SyncEngine.cursor = cursor; this@SyncEngine.history = history; identitySealed = sealed
                this@SyncEngine.account = account; this@SyncEngine.identity = identity; this@SyncEngine.api = api
            }
            rebuild()
            bump()
        }
    }

    private fun remapId(id: String, uid: Int): String {
        val match = Regex("^(notes|list|board|vault|settings|contacts|day)-${LOCAL_USER}(-.*)?$").matchEntire(id) ?: return id
        return "${match.groupValues[1]}-$uid${match.groupValues[2]}"
    }

    private fun remapData(value: Any?, mapping: Map<String, String>, uid: Int): Any? = when (value) {
        is JSONObject -> JSONObject().also { copy ->
            value.keys().forEach { key ->
                val item = value.get(key)
                copy.put(key, if (key in setOf("by", "created_by", "assignee") && item == LOCAL_USER) uid else remapData(item, mapping, uid))
            }
        }
        is JSONArray -> JSONArray().also { copy -> for (index in 0 until value.length()) copy.put(remapData(value.get(index), mapping, uid)) }
        is String -> mapping[value] ?: value
        else -> value
    }

    fun signOut() {
        stop()
        val oldApi = api
        saveJob?.cancel()
        scope.launch { try { oldApi?.logout() } catch (error: Exception) { } }
        credentials.clear()
        synchronized(lock) {
            forgetSpare(); sealedHere.clear()
            // With the lock held: from here on no answer to this session is written any more, see [over] (card 72d425ec).
            api = null; server = ""
            user = null; users = emptyList(); remote.clear(); fallen.clear(); pending.clear(); cursor = 0; history = History()
            identitySealed = null; plain.clear(); shareKeys.clear()
        }
        account = null; identity = null; stranger.value = false
        forgetTraces()
        localFiles.deleteRecursively()
        attachments.forget()
        waiting.forget()
        save()
        synchronized(store) { store.forget() }
        damageSeen()
        bump()
    }

    private fun forgetTraces() {
        openedPrefs.edit().clear().commit()
        uiPrefs.edit().apply { OF_THE_ACCOUNT.forEach { remove(it) } }.commit()
    }

    /** Whoever asked the server was signed out (or signed in as somebody else) before the answer came: it must not be written into
     *  what is there now. To be asked with the lock held. */
    private fun over(asked: Api) = api !== asked

    fun userName(id: Int): String = users.firstOrNull { it.id == id }?.name ?: "?"
    fun userById(id: Int): User? = users.firstOrNull { it.id == id }

    // ================================================================
    // ENCRYPTION
    // ================================================================

    fun keyFor(share: String?): ByteArray? = if (share == null) account?.privateKey else shareKeys[share]

    private fun encrypt(obj: SyncObject): JSONObject {
        val id = obj.id
        val data = obj.data
        if (obj.kind == "share") {
            val meta = JSONObject(data.toString()).apply { remove("keys") }
            return JSONObject().put("v", 2).put("keys", data.optJSONObject("keys") ?: JSONObject())
                .put("m", E2E.seal(shareKeys.getValue(id), meta, "$id|m"))
        }
        val key = keyFor(obj.share) ?: throw E2E.CryptoError("no key")
        if (obj.kind == "note") {
            val body = JSONObject()
            val meta = JSONObject(data.toString())
            for (field in listOf("body", "enc")) if (meta.has(field)) { body.put(field, meta.get(field)); meta.remove(field) }
            meta.remove("evicted")
            // Title and first line stay readable (for us) when only the metadata is kept on the phone.
            // Locked notes keep their title visible (like Apple's Notes) – still end-to-end
            // encrypted like all metadata; the preview would leak content.
            if (!data.has("enc")) meta.remove("title")
            meta.remove("preview")
            data.optJSONArray("body")?.let { blocks ->
                val lines = (0 until blocks.length()).mapNotNull { blocks.optJSONObject(it)?.optString("x")?.trim() }.filter { it.isNotEmpty() }
                meta.put("title", lines.firstOrNull()?.take(120) ?: "").put("preview", lines.drop(1).joinToString(" ").take(160))
            }
            return JSONObject().put("v", 2).put("m", E2E.seal(key, meta, "$id|m")).put("b", E2E.seal(key, body, "$id|b"))
        }
        return JSONObject().put("v", 2).put("m", E2E.seal(key, data, "$id|m"))
    }

    private fun decrypt(item: JSONObject): SyncObject? {
        val id = item.getString("id")
        val kind = item.getString("kind")
        val share = item.optString("share").takeIf { it.isNotEmpty() && it != "null" }
        val deleted = item.optBoolean("deleted")
        fun make(data: JSONObject) = SyncObject(id, kind, share, item.optInt("owner"), data, deleted,
            item.optLong("version"), item.optDouble("updated", 0.0), item.optInt("updated_by"))
        if (deleted) return make(JSONObject())
        val data = item.optJSONObject("data") ?: return null
        return try {
            if (kind == "share") {
                val wrapped = data.optJSONObject("keys")?.optJSONObject(userId.toString()) ?: return null
                val key = E2E.unwrapKey(identity!!, wrapped, id)
                shareKeys[id] = key
                val result = if (data.has("m")) E2E.open(key, data.getJSONObject("m"), "$id|m") else JSONObject()
                result.put("keys", data.optJSONObject("keys"))
                return make(result)
            }
            val key = keyFor(share) ?: return null
            val result = E2E.open(key, data.getJSONObject("m"), "$id|m")
            if (data.has("b")) {
                val body = E2E.open(key, data.getJSONObject("b"), "$id|b")
                body.keys().forEach { result.put(it, body.get(it)) }
            } else if (kind == "note") {
                result.put("evicted", true)
            }
            make(result)
        } catch (error: Exception) {
            null
        }
    }

    private fun pendingAsRemote(change: JSONObject): JSONObject {
        val existing = remote[change.getString("id")]
        return JSONObject()
            .put("id", change.getString("id")).put("kind", change.getString("kind"))
            .put("share", change.opt("share") ?: JSONObject.NULL)
            .put("owner", existing?.optInt("owner") ?: userId)
            .put("data", change.optJSONObject("data") ?: JSONObject())
            .put("deleted", change.optBoolean("deleted"))
            .put("version", change.optLong("base"))
            .put("updated", change.optDouble("updated", Model.now()))
            .put("updated_by", userId)
    }

    private fun rebuild() {
        synchronized(lock) {
            plain.clear()
            shareKeys.clear()
            if (account == null || identity == null) return
            for (item in remote.values.sortedBy { it.optString("kind") != "share" }) {
                decrypt(item)?.let { plain[it.id] = it }
            }
            for (change in pending.sortedBy { it.optString("kind") != "share" }) {
                decrypt(pendingAsRemote(change))?.let { plain[it.id] = it }
            }
        }
    }

    /** Like [rebuild], but only these objects – every change by anybody decrypted everything, and the screens waited for the
     *  lock meanwhile (card 32d99168). A changed share may open or close other objects, so then everything is done.
     *  Twin of rebuild_only in sync.py. */
    private fun rebuild(changed: Set<String>) {
        synchronized(lock) {
            if (account == null || identity == null) { rebuild(); return }
            val waiting = pending.associateBy { it.getString("id") }
            if (changed.any { id -> id in shareKeys || ((remote[id] ?: waiting[id])?.optString("kind") ?: plain[id]?.kind) == "share" }) {
                rebuild()
                return
            }
            for (id in changed) {
                // Local edits not yet on the server win, as in rebuild().
                val now = waiting[id]?.let { decrypt(pendingAsRemote(it)) } ?: remote[id]?.let { decrypt(it) }
                if (now != null) plain[id] = now else plain.remove(id)
            }
        }
    }

    // ================================================================
    // LOCAL OBJECTS
    // ================================================================

    fun all(kind: String): List<SyncObject> = synchronized(lock) { plain.values.filter { it.kind == kind && !it.deleted } }

    fun get(id: String): SyncObject? = synchronized(lock) { plain[id]?.takeIf { !it.deleted } }

    fun exists(id: String): Boolean = synchronized(lock) { plain.containsKey(id) || remote.containsKey(id) }

    private val sealedHere = mutableSetOf<String>()          // locked notes written here since the start, see [keepSpare]

    fun put(kind: String, data: JSONObject, share: String? = null, id: String? = null, members: List<Int>? = null): SyncObject {
        val objectId = id ?: UUID.randomUUID().toString().replace("-", "")
        // Card 8c843b1c: only its title is on the phone. Written like that, the note would be empty everywhere. See [complete].
        check(!data.optBoolean("evicted")) { "note without its content" }
        val obj = synchronized(lock) {
            val existing = plain[objectId]
            val clean = JSONObject(data.toString())
            val created = SyncObject(objectId, kind, share, existing?.owner ?: userId, clean, false,
                existing?.version ?: 0, Model.now(), userId)
            plain[objectId] = created
            if (kind == "note" && clean.has("enc")) sealedHere += objectId
            queue(created, members)
            created
        }
        persistSoon()
        bump()
        return obj
    }

    fun update(id: String, change: (JSONObject) -> Unit): SyncObject? = synchronized(lock) {
        // In one step: a version that came in between reading and writing would be overwritten.
        val obj = get(id) ?: return null
        if (obj.evicted) return null
        val data = JSONObject(obj.data.toString())
        change(data)
        put(obj.kind, data, obj.share, obj.id)
    }

    /** What was typed here with the key from before another device changed the notes password (2ab6d7bd): id → {of: nonce it was sealed with then,
     *  enc: the same with [spareKey]}. Twin of keep_spare in sync.py. */
    private var spare = JSONObject()
    private var spareKey: ByteArray? = null
    private fun spareKey(make: Boolean = false): ByteArray? {
        spareKey = spareKey ?: credentials.spareKey
        if (spareKey == null && make) spareKey = ByteArray(32).also { java.security.SecureRandom().nextBytes(it); credentials.spareKey = it }          // no keystore: as long as LiNotes runs
        return spareKey
    }

    /** What still counts: the note is here as it was then. Under the lock. */
    private fun spares(): Map<String, JSONObject> = spare.keys().asSequence().toList().mapNotNull { id -> spare.optJSONObject(id)?.let { id to it } }
        .filter { (id, one) -> get(id)?.data?.optJSONObject("enc")?.optString("n") == one.optString("of") }.toMap()

    /** An older LiNotes does not hand on the key from before, then nothing opens any more what was typed here with it. So that is put aside, and only
     *  that, with a key made for it, until the new password is entered here. The key from before is not kept: it might open more.
     *  Without „frueher“ every note the key from before still opens: the other device may not have known it. What that one seals anew and sends falls
     *  out by itself, see [spares]. */
    fun keepSpare(key: ByteArray) {
        val changed = synchronized(lock) {
            val now = spares().toMutableMap()
            val handedOn = (get("vault-$userId")?.data?.optJSONArray("frueher")?.length() ?: 0) > 0
            for (id in if (handedOn) pending.map { it.getString("id") }.toSet() + sealedHere else all("note").map { it.id }.toSet()) {
                val note = get(id)?.takeIf { it.kind == "note" && it.owner == userId } ?: continue
                val box = note.data.optJSONObject("enc") ?: continue
                if (now[id]?.optString("of") == box.optString("n")) continue
                val body = runCatching { Vault.openBody(key, box) }.getOrNull() ?: continue
                now[id] = JSONObject().put("of", box.getString("n")).put("enc", Vault.sealBody(spareKey(make = true)!!, body))
            }
            val before = spare.toString(); spare = JSONObject(now as Map<*, *>); spare.toString() != before
        }
        if (changed) persistSoon()
    }

    private fun forgetSpare() = synchronized(lock) { spare = JSONObject(); spareKey = null; credentials.spareKey = null }

    /** The notes password of now was entered: what was put aside gets the new one, unless that opens it already. Then nothing is aside any more. Blocking. */
    fun sealAnew(key: ByteArray) {
        val left = synchronized(lock) {
            if (spare.length() == 0) return
            val vault = get("vault-$userId")?.data ?: return
            val left = JSONObject()
            for ((id, one) in spares()) {
                val note = get(id) ?: continue
                if (runCatching { Vault.openBody(key, note.data.getJSONObject("enc"), vault) }.isSuccess) continue
                val body = spareKey()?.let { runCatching { Vault.openBody(it, one.getJSONObject("enc")) }.getOrNull() }
                if (body == null) left.put(id, one) else put("note", JSONObject(note.data.toString()).put("enc", Vault.sealBody(key, body)), note.share, id)
            }
            spare = left
            left.length()
        }
        try { save() } catch (error: java.io.IOException) { persistSoon(); return }          // no room: the key is kept for the next time
        if (left == 0) forgetSpare()
    }

    /** A new notes password (21bc1cb8): first every locked note is opened and sealed anew, then the password and all of them go in line in one
     *  step, the password first. If one cannot be opened nothing changes, and [NotDone] names it. Blocking. Returns the new key and how many. */
    fun changeVault(old: String, new: String, hint: String): Pair<ByteArray, Int> {
        val id = "vault-$userId"
        // What my other devices wrote has to be here: two new passwords at once would leave notes that only the lost one opens.
        try { pushOnce(); pullOnce() } catch (error: ApiException) {
            throw NotDone(tr("Das Notizen-Passwort wurde nicht geändert. Dafür braucht LiNotes eine Verbindung zum Server."), error)
        }
        repeat(5) {
            val vault = get(id) ?: throw Vault.WrongPassword()
            val oldKey = Vault.unlock(vault.data, old)
            sealAnew(oldKey)
            val (data, newKey) = Vault.create(new, hint)
            Vault.keepFormer(data, newKey, (listOf(oldKey) + Vault.former(vault.data, oldKey)).take(10))
            fun locked() = all("note").filter { it.owner == userId && Model.isLocked(it) }
            // Also those of which only the title is on this phone. Without a connection nothing changes.
            val ready = locked().map { complete(it) }.filter { it.data.has("enc") }.map { note ->
                val body = try { Vault.openBody(oldKey, note.data.getJSONObject("enc"), vault.data) } catch (error: Exception) {
                    throw NotDone(tr("Das Notizen-Passwort wurde nicht geändert. Eine gesperrte Notiz ließ sich nicht öffnen: „{title}“.", "title" to Model.title(note)), error)
                }
                note to JSONObject(note.data.toString()).put("enc", Vault.sealBody(newKey, body))
            }
            val done = synchronized(lock) {
                // Somebody wrote in one of them, or locked another one, in the meantime: once more from the start.
                val now = locked().associateBy { it.id }
                val same = get(id)?.data?.toString() == vault.data.toString() && now.keys == ready.map { it.first.id }.toSet() &&
                    ready.all { (note, _) -> now.getValue(note.id).let { it.evicted || it.data.toString() == note.data.toString() } }
                if (same) { put("vault", data, null, id); for ((note, sealed) in ready) put("note", sealed, note.share, note.id); sealedHere.clear() }
                same
            }
            if (done) return newKey to ready.size
        }
        throw NotDone(tr("Das Notizen-Passwort wurde nicht geändert, weil gerade an einer gesperrten Notiz geschrieben wird. Versuch es noch einmal."))
    }

    fun delete(id: String) {
        synchronized(lock) {
            val obj = plain[id] ?: return
            val gone = SyncObject(obj.id, obj.kind, obj.share, obj.owner, JSONObject(), true, obj.version, Model.now(), userId)
            plain[id] = gone
            queue(gone, null)
            if (obj.kind == "note") changeMarks { Marks.deleted(it, id) }
        }
        persistSoon()
        bump()
    }

    private fun queue(obj: SyncObject, members: List<Int>?) {
        val change = JSONObject()
            .put("id", obj.id).put("kind", obj.kind).put("share", obj.share ?: JSONObject.NULL)
            .put("data", if (obj.deleted) JSONObject() else encrypt(obj))
            .put("deleted", obj.deleted).put("base", obj.version).put("updated", obj.updated)
        if (obj.kind == "share") {
            val list = members ?: obj.data.optJSONObject("keys")?.keys()?.asSequence()?.map { it.toInt() }?.filter { it != userId }?.toList() ?: emptyList()
            change.put("members", JSONArray(list))
        }
        // What this change started from: tells later which fields were really changed here (card bb77f3d7).
        remote[obj.id]?.takeIf { !it.optBoolean("deleted") }?.let { change.put("ancestor", origin(it)) }
        val index = pending.indexOfFirst { it.getString("id") == obj.id }
        if (index >= 0) {
            val waiting = pending[index]
            change.put("base", waiting.optLong("base")).put("ancestor", waiting.opt("ancestor")).put("sent", waiting.opt("sent"))
            // Move to the end: a new share must reach the server before the objects moved into it.
            pending.removeAt(index)
        }
        pending.add(change)
        countRejected()
        wake.trySend(Unit)
    }

    private fun shareOf(item: JSONObject) = item.optString("share").takeIf { it.isNotEmpty() && it != "null" }
    private fun origin(item: JSONObject) = JSONObject().put("data", item.optJSONObject("data")).put("share", item.opt("share") ?: JSONObject.NULL)

    /** Recognizes a version already sent whose answer never arrived. */
    private fun fingerprint(change: JSONObject) = java.security.MessageDigest.getInstance("SHA-256")
        .digest(Merge.canonical(origin(change)).toByteArray()).joinToString("") { "%02x".format(it) }

    internal fun bump() {
        revision.value = revision.value + 1
    }

    // ================================================================
    // SHARES
    // ================================================================

    /** Objects that move together with `obj` into or out of a share. A folder takes everything
     *  inside along (like Apple's shared folders): subfolders, their notes, lists with items,
     *  boards with columns and cards – same as container_members in linux/linotes/sync.py. */
    private fun containerMembers(obj: SyncObject): List<SyncObject> = listOf(obj) + when (obj.kind) {
        "folder" -> {
            val folders = all("folder")
            val tree = mutableSetOf(obj.id)
            val subfolders = mutableListOf<SyncObject>()
            val todo = ArrayDeque(listOf(obj.id))
            while (todo.isNotEmpty()) {
                val parent = todo.removeFirst()
                for (folder in folders) if (folder.data.optString("parent") == parent && tree.add(folder.id)) { subfolders.add(folder); todo.add(folder.id) }
            }
            subfolders + all("note").filter { it.data.optString("folder") in tree } +
                (all("list") + all("board") + all("plan")).filter { it.data.optString("folder") in tree }.flatMap { containerMembers(it) }
        }
        "list" -> all("item").filter { it.data.optString("list") == obj.id }
        "board" -> (all("column") + all("card")).filter { it.data.optString("board") == obj.id }
        else -> emptyList()
    }

    /** Move a folder ("parent") or list/board ("folder") into a folder (null = top / none). Into a
     *  shared folder it takes on that share with everything inside (re-encrypted); out of it, it
     *  becomes private again – unless it was shared on its own. Blocking (pictures are re-uploaded). */
    fun shareAfterMove(obj: SyncObject, folderId: String?): String? {
        val field = if (obj.kind == "folder") "parent" else "folder"
        val target = folderId?.let { get(it) }
        val oldPlace = obj.data.optString(field).takeIf { it.isNotEmpty() && it != "null" }?.let { get(it) }
        return when {
            target?.share != null -> target.share
            obj.share == null || sharedOnItsOwn(obj) -> obj.share
            // it was shared through its old folder, which may be gone by now
            oldPlace?.share == obj.share || !get(obj.share)?.data?.optString("target").isNullOrEmpty() -> null
            else -> obj.share
        }
    }

    /** The share was made for this object, not for a folder around it. Twin of shared_on_its_own in sync.py. */
    fun sharedOnItsOwn(obj: SyncObject): Boolean = obj.share != null && get(obj.share)?.data?.optString("target") == obj.id

    private fun someoneLoses(item: SyncObject, members: Collection<Int>) =
        item.owner == userId && sharedOnItsOwn(item) && (shareMembers(item.share) - userId - members.toSet()).isNotEmpty()

    /** Would someone I shared this with on its own no longer see it in that folder (b12a85f8)? */
    fun losesByMoving(objectId: String, folderId: String): Boolean {
        val obj = get(objectId) ?: return false
        val share = shareAfterMove(obj, folderId)
        return share != obj.share && someoneLoses(obj, shareMembers(share))
    }

    private fun losesInside(obj: SyncObject, members: Collection<Int>) = containerMembers(obj).any { it.id != obj.id && someoneLoses(it, members) }

    /** The same for what lies in a folder that goes into another one. */
    fun losesInsideByMoving(objectId: String, folderId: String?): Boolean {
        val obj = get(objectId) ?: return false
        val share = shareAfterMove(obj, folderId)
        return share != obj.share && losesInside(obj, shareMembers(share))
    }

    /** The same when a folder is shared with exactly [members]. Only adding people moves nothing, see [setSharing]. */
    fun losesInsideBySharing(objectId: String, members: Collection<Int>): Boolean {
        val obj = get(objectId) ?: return false
        if (sharedOnItsOwn(obj) && members.containsAll(shareMembers(obj.share) - userId)) return false
        return losesInside(obj, members)
    }

    fun moveToFolder(objectId: String, folderId: String?) {
        val obj = get(objectId) ?: return
        val field = if (obj.kind == "folder") "parent" else "folder"
        val share = shareAfterMove(obj, folderId)
        if (share == obj.share) {
            update(objectId) { if (folderId != null) it.put(field, folderId) else it.remove(field) }
            return
        }
        // Everything is loaded and re-encrypted first; nothing changes if a part of it cannot be had.
        val ready = containerMembers(obj).map { complete(it) }.map { full ->
            val target = if (staysPrivate(full)) null else share
            Triple(full, if (target == full.share) JSONObject(full.data.toString()) else rekeyFiles(full, target), target)
        }
        for ((full, data, target) in ready) {
            if (full.id == objectId) { if (folderId != null) data.put(field, folderId) else data.remove(field) }
            else if (target == full.share) continue
            put(full.kind, data, target, full.id)
        }
    }

    /** Moves a note into a folder and into its share; shared on its own it stays so in a private folder. Blocking. */
    fun moveNote(noteId: String, folder: SyncObject) {
        val full = complete(get(noteId) ?: return)
        if (folder.share != null && staysPrivate(full)) throw NotDone(tr("Gesperrte Notizen können nicht geteilt werden."))
        val share = shareAfterMove(full, folder.id)
        val data = if (share != full.share) rekeyFiles(full, share) else JSONObject(full.data.toString())
        put("note", data.put("folder", folder.id), share, noteId)
    }

    /** Out of the trash again. Is its folder gone, it goes into my own one and out of that folder's share, with its files (a764007c).
     *  Returns the name of that folder then, null: it is where it was. Blocking. Twin of restore_note in sync.py. */
    fun restoreNote(noteId: String): String? {
        val full = complete(get(noteId) ?: return null)
        val home = if (get(full.data.optString("folder")) == null) Model.privateFolder(userId) else null
        // Someone else's cannot leave its share: the server lets only its owner do that.
        val share = if (home != null && full.owner == userId) shareAfterMove(full, home) else full.share
        val data = if (share != full.share) rekeyFiles(full, share) else JSONObject(full.data.toString())
        data.remove("trashed")
        if (home != null) data.put("folder", home)
        put("note", data, share, noteId)
        return home?.let { get(it)?.data?.optString("name").orEmpty().ifEmpty { tr("Notizen") } }
    }

    /** [update] also for a note of which only the title is here: its content is fetched first (fcd46610). Blocking then; throws if it cannot be had. */
    fun change(id: String, edit: (JSONObject) -> Unit): SyncObject? {
        repeat(3) {         // it may be put away again in between
            complete(get(id) ?: return null)
            update(id, edit)?.let { return it }
        }
        throw NotDone(tr("„{name}“ ließ sich nicht vom Server laden. Es wurde nichts geändert.", "name" to (get(id)?.let { Model.title(it) } ?: "")))
    }

    /** The note with its content, from the server if only its title is kept here. Throws if it cannot be had: nobody may go on with half a note. */
    fun complete(item: SyncObject): SyncObject {
        if (!item.evicted) return item
        val full = try { fetchNote(item.id) } catch (error: ApiException) { null }
        if (full == null || full.evicted)
            throw NotDone(tr("„{name}“ ließ sich nicht vom Server laden. Es wurde nichts geändert.", "name" to Model.title(item)))
        return full
    }

    /** Card d614aaa6: a locked note is never shared, also not with the folder it is in – its title would be readable. */
    private fun staysPrivate(item: SyncObject) = item.kind == "note" && Model.isLocked(item)

    /** How many locked notes inside stay private although [objectId] is shared. */
    fun lockedInside(objectId: String): Int = get(objectId)?.let { obj -> containerMembers(obj).count { it.id != obj.id && it.owner == userId && staysPrivate(it) } } ?: 0

    fun shareMembers(shareId: String?): List<Int> {
        val share = shareId?.let { get(it) } ?: return emptyList()
        return share.data.optJSONObject("keys")?.keys()?.asSequence()?.map { it.toInt() }?.sorted()?.toList() ?: emptyList()
    }

    /** Share `objectId` with exactly `memberIds`; empty = private again. Blocking (network for pictures).
     *  Removing someone always rotates the key (card 5939587a: „Privatsphäre first“): own objects move at once;
     *  other people's stay readable in the old share for those who remain until their owners move them
     *  ([followMovedShares], twin of sync.py). */
    fun setSharing(objectId: String, memberIds: List<Int>): String? {
        val obj = get(objectId) ?: return null
        // Card 67a81d2c: only the owner can share (anyone else only made an empty share and was told „geteilt“). Twin of sync.py.
        if (obj.owner != userId) throw NotDone(tr("Nur {name} kann das teilen.", "name" to userName(obj.owner)))
        val members = memberIds.toSet().minus(userId).sorted()
        if (members.isNotEmpty() && staysPrivate(obj)) throw NotDone(tr("Gesperrte Notizen können nicht geteilt werden."))
        val current = obj.share
        val currentMembers = shareMembers(current).toSet().minus(userId)
        if (current != null && members.toSet() == currentMembers) return current
        val old = current?.let { get(it) }
        val ownShare = old != null && old.owner == userId && old.data.optString("target") == objectId
        val foreign = containerMembers(obj).filter { it.owner != userId }
        // Card fc38cfad (lost cards twice on 08.10.): the server lets only an object's owner move it to another share, so
        // other people's cards stayed behind in the old share – whose keys were then emptied. Adding people keeps the
        // share and wraps its key for them.
        lockedOut()     // before anyone new gets the key
        if (ownShare && members.containsAll(currentMembers)) {
            rewrapShare(current!!, members)
            return current
        }
        // Loaded before anything changes: a note whose content is only on the server must come here first (card 8c843b1c).
        val inside = containerMembers(obj).filter { it.owner == userId }.map { complete(it) }   // others' the server would refuse (card fc38cfad)
        var newShare: String? = null
        if (members.isNotEmpty()) {
            newShare = "share-" + UUID.randomUUID().toString().replace("-", "")
            val key = E2E.newKey()
            shareKeys[newShare] = key
            val keys = JSONObject()
            for (uid in listOf(userId) + members) {
                val target = userById(uid) ?: throw IllegalStateException(tr("Unbekannter Account"))
                keys.put(uid.toString(), E2E.wrapKey(key, target.identity, newShare))
            }
            // Pictures need the new share on the server, so it goes first; the objects follow once all of them are ready.
            put("share", JSONObject().put("keys", keys).put("target", objectId)
                .put("name", obj.data.optString("name").ifEmpty { obj.kind }), newShare, newShare, members)
        }
        val ready = inside.map { full ->
            val target = if (staysPrivate(full)) null else newShare
            Triple(full, if (target == full.share) null else rekeyFiles(full, target), target)
        }
        for ((full, data, target) in ready) if (data != null) put(full.kind, data, target, full.id)
        // The old share is emptied only when it was this object's own and nothing of anyone else is left in it – a
        // folder's share stays for the folder (card fc38cfad). With others' objects inside it keeps only those who stay
        // and points to the new share: their owners move them there on their next sync (card 5939587a).
        if (current != null && current != newShare && ownShare) {
            val data = JSONObject(old!!.data.toString())
            if (foreign.isNotEmpty()) {
                val stay = (listOf(userId) + members).map { it.toString() }.toSet()
                val had = data.optJSONObject("keys") ?: JSONObject()
                val keys = JSONObject()
                for (uid in had.keys()) if (uid in stay) keys.put(uid, had.get(uid))
                put("share", data.put("keys", keys).put("moved_to", newShare ?: JSONObject.NULL), current, current, members)
            } else put("share", data.put("keys", JSONObject()), current, current, emptyList())
        }
        return newShare
    }

    /** Someone was removed from a share holding my objects (card 5939587a): the share now points to its successor – I move
     *  mine there, re-encrypted with its key. The share's owner empties it once nothing is left inside. Twin of sync.py. */
    fun followMovedShares(): Boolean {
        data class Move(val share: SyncObject, val target: String, val mine: List<SyncObject>, val others: Int)
        val moves = synchronized(lock) {
            plain.values.filter { it.kind == "share" && !it.deleted }.mapNotNull { share ->
                val target = share.data.optString("moved_to").takeIf { it.isNotEmpty() && it != "null" && shareKeys.containsKey(it) }
                    ?: return@mapNotNull null
                val inside = plain.values.filter { it.share == share.id && it.kind != "share" && !it.deleted }
                val mine = inside.filter { it.owner == userId }
                Move(share, target, mine, inside.size - mine.size)
            }
        }
        for (move in moves) {
            var left = 0
            for (item in move.mine) {
                try {
                    val full = complete(item)
                    val target = if (staysPrivate(full)) null else move.target
                    put(full.kind, rekeyFiles(full, target), target, full.id)
                } catch (error: NotDone) { left++ }       // next time
            }
            if (left > 0) continue
            if (move.share.owner == userId && move.others == 0 && (move.share.data.optJSONObject("keys")?.length() ?: 0) > 0)
                put("share", JSONObject(move.share.data.toString()).put("keys", JSONObject()), move.share.id, move.share.id, emptyList())
        }
        val followed = followContainerShares() or lockedOut()
        return moves.any { it.mine.isNotEmpty() } || followed
    }

    /** Locked notes of mine that once went along with a shared folder come back out of its share (card d614aaa6). */
    private fun lockedOut(): Boolean {
        val out = synchronized(lock) { plain.values.filter { !it.deleted && it.share != null && it.owner == userId && staysPrivate(it) } }
        var moved = false
        for (note in out) try { complete(note).let { put("note", JSONObject(it.data.toString()), null, it.id) }; moved = true } catch (error: NotDone) { }  // next time
        return moved
    }

    /** Card 67a81d2c (20.10.2026, LiLaunch board): a board in a shared folder was shared on its own with one more person.
     *  It got a new share; other people's cards stayed in the folder's share (which keeps its target, no moved_to), so the
     *  new person saw only the owner's cards. Rule: my cards, columns and list items follow the share of their board/list
     *  when I hold its key. Twin of sync.py. */
    private fun followContainerShares(): Boolean {
        val containerField = mapOf("card" to "board", "column" to "board", "item" to "list")
        val moves = synchronized(lock) {
            plain.values.mapNotNull { item ->
                val field = containerField[item.kind] ?: return@mapNotNull null
                if (item.deleted || item.owner != userId) return@mapNotNull null
                val container = plain[item.data.optString(field)] ?: return@mapNotNull null
                if (container.deleted) return@mapNotNull null
                val target = container.share ?: return@mapNotNull null
                if (target == item.share || !shareKeys.containsKey(target)) return@mapNotNull null
                item to target
            }
        }
        var moved = false
        for ((item, target) in moves) try { put(item.kind, rekeyFiles(item, target), target, item.id); moved = true } catch (error: NotDone) { }
        return moved
    }

    /** The share's key, wrapped for exactly the owner and `members`: those who stay keep their entry, new ones get the
     *  same key – nothing is re-encrypted, nobody's objects move (card fc38cfad). */
    private fun rewrapShare(shareId: String, members: List<Int>) {
        val old = get(shareId) ?: return
        val key = shareKeys[shareId] ?: throw IllegalStateException(tr("Unbekannter Account"))
        val had = old.data.optJSONObject("keys") ?: JSONObject()
        val keys = JSONObject()
        for (uid in listOf(userId) + members) {
            val wrapped = had.optJSONObject(uid.toString()) ?: run {
                val target = userById(uid) ?: throw IllegalStateException(tr("Unbekannter Account"))
                E2E.wrapKey(key, target.identity, shareId)
            }
            keys.put(uid.toString(), wrapped)
        }
        put("share", JSONObject(old.data.toString()).put("keys", keys), shareId, shareId, members)
    }

    fun rekeyFiles(item: SyncObject, newShare: String?): JSONObject {
        val data = JSONObject(item.data.toString())
        val body = data.optJSONArray("body") ?: return data
        for (index in 0 until body.length()) {
            val block = body.optJSONObject(index) ?: continue
            // Pictures, attached files and link-preview pictures are encrypted with the share's key.
            if (block.optString("t") in setOf("image", "file", "link") && block.optString("f").isNotEmpty()) {
                val content = try { fetchFile(block.getString("f"), item.share) } catch (error: Exception) {
                    if (error is ApiException && error.status != 404) throw NotDone(tr("Ein Bild oder eine Datei ließ sich nicht übertragen. Es wurde nichts geändert."), error)
                    continue        // gone from the server or never readable: the note goes without it, the reference stays
                }
                try { block.put("f", uploadFile(content, newShare)) } catch (error: ApiException) {
                    throw NotDone(tr("Ein Bild oder eine Datei ließ sich nicht übertragen. Es wurde nichts geändert."), error)
                }
            }
        }
        return data
    }

    private fun fileBlocks(data: JSONObject): List<JSONObject> {
        val body = data.optJSONArray("body") ?: return emptyList()
        return (0 until body.length()).mapNotNull { body.optJSONObject(it) }.filter { it.optString("t") in setOf("image", "file", "link") && it.optString("f").isNotEmpty() }
    }

    /** Once per phone: pictures and files that earlier versions left behind when something was shared are still encrypted for the place they
     *  were in, and nobody but me can open them. They are transferred now (card 8c843b1c). Twin of repair_files in sync.py. */
    fun repairFiles() {
        val whose = "$userId@$server"
        if (api == null || uiPrefs.getString("files_checked", null) == whose) return
        try {
            val mine = synchronized(lock) {
                plain.values.filter { it.owner == userId && !it.deleted && !it.evicted && it.share in shareKeys && fileBlocks(it.data).isNotEmpty() }.map { it.id }
            }
            for (id in mine) {
                val item = get(id) ?: continue
                val share = item.share ?: continue
                if (item.deleted || item.evicted) continue
                val better = HashMap<String, String>()
                for (reference in fileBlocks(item.data).map { it.getString("f") }.distinct())
                    leftBehind(reference, share)?.let { better[reference] = uploadFile(it, share) }
                if (better.isEmpty()) continue
                synchronized(lock) {        // into what the note says by now
                    val now = get(id)
                    if (now != null && !now.deleted && now.share == share)
                        update(id) { data -> for (block in fileBlocks(data)) better[block.getString("f")]?.let { block.put("f", it) } }
                }
            }
            if (whose == "$userId@$server") uiPrefs.edit().putString("files_checked", whose).apply()
        } catch (error: Exception) {
            // no connection, no room: the next start goes on
        }
    }

    /** What is in the file, if it is not encrypted for this share but for another place of mine. */
    private fun leftBehind(reference: String, share: String): ByteArray? {
        val fileId = reference.substringBefore(":")
        if (fileId == "local") return null
        val name = reference.substringAfter(":", fileId)
        if (!Attachments.isName(fileId) || !Attachments.isName(name)) return null
        val blob = try { (api ?: throw OfflineException("no session")).download(fileId) } catch (error: ApiException) {
            if (error.status == 404) return null
            throw error
        }
        val (right, others) = synchronized(lock) { shareKeys[share] to listOfNotNull(account?.privateKey) + shareKeys.filterKeys { it != share }.values }
        fun open(key: ByteArray) = try { E2E.openBytes(key, blob, name) } catch (error: E2E.CryptoError) { null }
        if (right == null || open(right) != null) return null
        return others.firstNotNullOfOrNull { open(it) }
    }

    // ================================================================
    // KEEPING NOTES ON THE PHONE
    // ================================================================

    fun keepDefault(): String = get("settings-$userId")?.data?.optString("keep")?.ifEmpty { null } ?: Keep.DEFAULT

    fun setKeepDefault(value: String) {
        val existing = get("settings-$userId")?.data ?: JSONObject()
        put("settings", JSONObject(existing.toString()).put("keep", value), null, "settings-$userId")
    }

    // --- key file: recommended, never forced (first start stays simple) ---

    private fun settings(): JSONObject = get("settings-$userId")?.data ?: JSONObject()

    private fun updateSettings(change: (JSONObject) -> Unit) { synchronized(lock) {     // in one step, as in [update]
        val data = JSONObject(settings().toString())
        change(data)
        put("settings", data, null, "settings-$userId")
    } }

    /** How note lists are sorted – synced, so all devices show the same order. */
    fun noteSort(): String = settings().optString("note_sort", "modified")

    fun setNoteSort(order: String) = updateSettings { it.put("note_sort", order) }

    /** Bookmarks (8e7f3e21), see [Marks]. */
    fun marks(): List<JSONObject> = Marks.of(settings())

    fun changeMarks(change: (List<JSONObject>) -> List<JSONObject>) { synchronized(lock) {
        val before = marks()
        val after = change(before)
        if (after != before) updateSettings { Marks.into(it, after) }
    } }

    /** Profi-Funktionen (code colors, footnotes …): off by default so the app stays simple
     *  ("Tante Erna" first); a setting of the account, so every device follows. */
    var proFeatures: Boolean
        get() = settings().optBoolean("pro", false)
        set(value) = updateSettings { it.put("pro", value) }

    /** The folder the notes for a day go to (34ea608b); null: the private one. Synced like the rest. */
    var dayFolder: String?
        get() = settings().optString("day_folder").ifEmpty { null }
        set(value) = updateSettings { if (value == null) it.remove("day_folder") else it.put("day_folder", value) }

    fun keyfileSaved(): Boolean = settings().optDouble("keyfile_saved", 0.0) > 0

    fun markKeyfileSaved() = updateSettings { it.put("keyfile_saved", System.currentTimeMillis() / 1000.0) }

    /** A gentle reminder once the account has been in use for a few days – never at the first start. */
    fun keyfileHintDue(): Boolean {
        if (isLocal || keyfileSaved()) return false
        val now = System.currentTimeMillis() / 1000.0
        val since = settings().optDouble("since", 0.0)
        if (since <= 0) { updateSettings { it.put("since", now) }; return false }
        return now - since > 3 * 86400 && now > settings().optDouble("keyfile_hint_until", 0.0)
    }

    fun snoozeKeyfileHint() = updateSettings { it.put("keyfile_hint_until", System.currentTimeMillis() / 1000.0 + 30 * 86400) }

    fun keepOf(note: SyncObject): String = note.data.optString("keep").ifEmpty { keepDefault() }

    // --- changes by others in shared notes (like Apple's highlights) ---
    // What I saw last of each shared note is remembered on this device (same as Ubuntu's activity.py).

    // Of the text only a fingerprint per line is kept, made with a key of the account: enough to compare, nothing to read
    // (card 72d425ec; up to 2.3.3 it was the text). As on Ubuntu; each app keeps its own.
    private fun seenNotes(): JSONObject = try { JSONObject(uiPrefs.getString("seen-notes", "{}") ?: "{}") } catch (error: Exception) { JSONObject() }

    /** The note's id is part of it, so the same line in two notes does not look the same. */
    private fun fingerprints(id: String, lines: List<String>): JSONArray? {
        val own = E2E.hmac(keyFor(null) ?: return null, "linotes seen $id".toByteArray())
        return JSONArray(lines.map { E2E.toHex(E2E.hmac(own, it.toByteArray())).take(24) })
    }

    /** What versions up to 2.3.3 kept as text. */
    private fun forgetSeenText() {
        val seen = seenNotes()
        val old = seen.keys().asSequence().filter { seen.optJSONObject(it)?.has("l") == true }.toList().ifEmpty { return }
        for (id in old) {
            val entry = seen.getJSONObject(id)
            val lines = entry.remove("l") as? JSONArray ?: continue
            if (get(id)?.data?.has("enc") == false) fingerprints(id, (0 until lines.length()).map { lines.optString(it) })?.let { entry.put("h", it) }
        }
        uiPrefs.edit().putString("seen-notes", seen.toString()).commit()
    }

    /** Notes I have never opened count as new only for changes after this feature arrived. */
    private fun activitySince(): Double {
        val first = uiPrefs.getLong("activity-since", 0)
        if (first > 0) return first / 1000.0
        val now = System.currentTimeMillis()
        uiPrefs.edit().putLong("activity-since", now).apply()
        return now / 1000.0
    }

    /** I have seen this version (opened it, or saved it myself). */
    fun rememberSeen(note: SyncObject, blocks: JSONArray) {
        if (note.share == null) return
        if (user == null) return
        val seen = seenNotes()
        // Of a locked note only when: the account's key must not tell anything about what the notes password protects.
        val lines = if (note.data.has("enc")) null else fingerprints(note.id, Model.blockLines(blocks))
        seen.put(note.id, JSONObject().put("t", Model.modified(note)).put("h", lines))
        uiPrefs.edit().putString("seen-notes", seen.toString()).apply()
    }

    fun changedByOther(note: SyncObject) = note.share != null && note.updatedBy != 0 && note.updatedBy != userId

    /** A dot in the list: someone else changed it since I looked (Apple: the blue dot). */
    fun unread(note: SyncObject): Boolean {
        if (!changedByOther(note) || note.data.has("trashed")) return false
        val snapshot = seenNotes().optJSONObject(note.id)
        return Model.modified(note) > (snapshot?.optDouble("t") ?: activitySince()) + 1
    }

    /** Lines (block indices) changed by someone else since my last view, null: nothing to show. */
    fun changesSinceSeen(note: SyncObject, blocks: JSONArray): List<Int>? {
        val snapshot = seenNotes().optJSONObject(note.id) ?: return null
        if (!unread(note)) return null
        val old = snapshot.optJSONArray("h")?.takeIf { !note.data.has("enc") } ?: return null
        val new = fingerprints(note.id, Model.blockLines(blocks)) ?: return null
        fun JSONArray.all() = (0 until length()).map { optString(it) }
        return Model.changedLines(old.all(), new.all()).ifEmpty { null }
    }

    fun markOpened(id: String) {
        if (user != null) openedPrefs.edit().putLong(id, System.currentTimeMillis() / 1000).apply()
    }

    private fun shouldEvict(note: SyncObject, now: Double): Boolean {
        if (server.isEmpty()) return false
        if (note.deleted || note.evicted || note.id == openNote) return false
        if (note.data.optBoolean("pinned")) return false
        val keep = keepOf(note)
        if (keep == Keep.ALWAYS) return false
        if (keep == Keep.SERVER) return true
        val days = keep.toIntOrNull() ?: return false
        val lastUse = maxOf(openedPrefs.getLong(note.id, 0).toDouble(), Model.modified(note))
        return now - lastUse > days * 86_400
    }

    /** Remove note contents from the phone according to the chosen period. */
    fun evict(): Int {
        val now = Model.now()
        var count = 0
        if (stranger.value) return 0          // what is here may be the only copy left
        synchronized(lock) {
            val pendingIds = pending.map { it.getString("id") }.toSet()
            for (note in plain.values.filter { it.kind == "note" }.toList()) {
                if (note.id in pendingIds || !shouldEvict(note, now)) continue
                val old = remote[note.id] ?: continue
                if (old.optLong("version") == 0L) continue          // the server does not have it (card e7b89296)
                val item = JSONObject(old, old.keys().asSequence().toList().toTypedArray())     // a copy: save() may be writing the old one
                old.optJSONObject("data")?.let { data -> item.put("data", JSONObject(data, data.keys().asSequence().filter { it != "b" }.toList().toTypedArray())) }
                remote[note.id] = item
                decrypt(item)?.let { plain[note.id] = it }
                count++
            }
        }
        if (count > 0) {
            save()
            bump()
        }
        return count
    }

    /** Load an evicted note's content from the server (blocking). */
    fun fetchNote(id: String): SyncObject? {
        val asked = api ?: return null
        val item = asked.getObject(id)
        synchronized(lock) {
            if (over(asked)) return null
            remote[id] = item
            decrypt(item)?.let { plain[id] = it }
        }
        save()
        bump()
        return get(id)
    }

    // ================================================================
    // BACKGROUND SYNC
    // ================================================================

    fun start() {
        if (isLocal) scope.launch { waiting.sendAll() }
        if (jobs.isNotEmpty() || api == null) return
        retryRejected()     // the server may have more room or know the person by now
        jobs = listOf(scope.launch { if (lockedOut()) bump() }, scope.launch { pushLoop() }, scope.launch { pullLoop() }, scope.launch { channelLoop() },
            scope.launch { while (cursor == 0L) delay(2_000); repairFiles() },
            scope.launch { while (true) { delay(if (isComplete && waiting.sendAll()) 10_000 else 30_000) } })
        wake.trySend(Unit)
    }

    fun stop() {
        jobs.forEach { it.cancel() }
        jobs = emptyList()
        save()
    }

    /** How long to wait while the server does not know the sign-in; shorter in the tests. */
    internal var unknownPause = 60_000L
    private val asking = Any()
    private var askedAt = -900_000L
    private var tappedAt = -120_000L
    private var signedInAt = -60_000L
    private val tries = MutableStateFlow(0)

    /**
     * The server does not accept the sign-in of this device. No device can be signed out from another one, so this never means "clean up here":
     * the server has an empty data directory, an older backup, or the account was deleted there. Everything stays, the keys as well.
     * If the server still opens this very account with its key (an older backup), syncing goes on with a new sign-in. Returns whether it does.
     * [used] is the sign-in that was refused.
     */
    fun signInAgain(used: String? = api?.token): Boolean = synchronized(asking) {
        val asked = api ?: return false
        val me = user ?: return false
        val mine = account ?: return false
        val now = SystemClock.elapsedRealtime()
        if (asked.token != used) return true          // the other loop just did
        if (now - signedInAt < 60_000) return false
        // Every wrong answer counts on the server, for all devices behind one address.
        if (stranger.value && now - askedAt < 900_000) return false
        askedAt = now
        val answer = try { Api(asked.server).login(me.username, mine.auth, deviceName) } catch (error: ApiException) {
            if (error.status == 401 && !over(asked)) stranger.value = true
            return false
        } catch (error: Exception) { return false }
        val token = answer.optString("token")
        // The name alone proves nothing: somebody else may have taken it on a new server.
        val same = answer.optJSONObject("user")?.optInt("id") == me.id && answer.optJSONObject("identity")?.optString("pub") == identity?.public
        if (!same || over(asked)) {
            try { Api(asked.server, token).logout() } catch (error: Exception) { }
            if (!over(asked)) stranger.value = true
            return false
        }
        asked.token = token
        credentials.save(kept(me.id, token, mine))
        signedInAt = now
        stranger.value = false
        true
    }

    /** "Try again", blocking: the next question does not wait for its time. Returns whether the server knows the account now. */
    fun askAgain(): Boolean {
        synchronized(asking) { askedAt = -900_000; tappedAt = SystemClock.elapsedRealtime() }
        val used = api?.token
        try { pullOnce(); stranger.value = false } catch (error: ApiException) { if (error.status == 401) signInAgain(used) } catch (error: Exception) { }
        tries.value++          // the loops do not wait any longer either
        return !stranger.value
    }

    /** Every wrong answer counts on the server, and after ten in a quarter of an hour it refuses everybody behind this address.
     *  So at most every two minutes. */
    fun mayAsk() = SystemClock.elapsedRealtime() - tappedAt >= 120_000

    private suspend fun pauseUnknown() {
        online.value = false
        val seen = tries.value
        withTimeoutOrNull(unknownPause) { tries.first { it != seen } }
    }

    private suspend fun pushLoop() {
        var backoff = 2_000L
        while (scope.isActive) {
            withTimeoutOrNull(30_000) { wake.receive() }
            delay(500)
            val used = api?.token
            try {
                pushOnce()
                backoff = 2_000
            } catch (error: OfflineException) {
                online.value = false
                delay(backoff)
                backoff = (backoff * 2).coerceAtMost(60_000)
                wake.trySend(Unit)
            } catch (error: ApiException) {
                if (error.status == 401) { if (!signInAgain(used)) pauseUnknown(); wake.trySend(Unit); continue }
                delay(5_000)
            } catch (error: Exception) {
                delay(5_000)
                wake.trySend(Unit)
            }
        }
    }

    /** One at a time: sharing sends too, beside the loop. */
    private val sending = Any()
    fun pushOnce() = synchronized(sending) { push() }

    private fun push() {
        val api = api ?: return
        val batch = synchronized(lock) {
            nextBatch().onEach { sent ->
                // Noted before sending: if the answer gets lost, my own version on the server is not taken for someone else's.
                val mark = fingerprint(sent)
                val change = pending.first { it.getString("id") == sent.getString("id") }
                val marks = change.optJSONArray("sent")?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
                if (mark !in marks) change.put("sent", JSONArray(marks.takeLast(4) + mark))
            }
        }
        if (batch.isEmpty()) return
        try { save() } catch (error: java.io.IOException) { unsaved.value = true }      // storage full – sending is worth more now
        val wire = JSONArray(batch.map { change ->
            JSONObject(change.toString()).apply { LOCAL_FIELDS.forEach { remove(it) } }.put("strict", change.getString("kind") in STRICT_KINDS)
        })
        val (known, seen) = synchronized(lock) { history.epochs to seen() }
        val answer = try {
            api.push(wire, known, seen).also { batchLimit = 200 }
        } catch (error: ApiException) {
            if (error.code == "rewound") { pullOnce(); wake.trySend(Unit); return }          // reads everything again, then these changes go out
            if (error.status != 413) throw error
            if (batch.size > 1) {
                // Too much at once for this server: smaller portions, so that one large change does not hold up the others.
                batchLimit = batch.size / 2
                wake.trySend(Unit)
                return
            }
            JSONObject().put("results", JSONArray().put(JSONObject().put("status", "too-large")))
        }
        val results = answer.getJSONArray("results")
        online.value = true
        val conflicts = mutableListOf<String>()
        val changed = mutableSetOf<String>()
        val rescued = mutableListOf<Pair<String, String?>>()
        synchronized(lock) {
            if (over(api)) return
            knowEpoch(answer)
            batch.forEachIndexed { index, sent ->
                val result = results.optJSONObject(index) ?: return@forEachIndexed
                val id = sent.getString("id")
                val status = result.optString("status")
                val change = pending.firstOrNull { it.getString("id") == id }
                val untouched = change != null && change.optJSONObject("data")?.toString() == sent.optJSONObject("data")?.toString()
                if (status == "conflict") {
                    conflicts.add(id)       // stays in line until it is settled (card 8c843b1c)
                    return@forEachIndexed
                }
                if (status == "ok") {
                    val version = result.optLong("version")
                    if (sent.optBoolean("deleted") && sent.optString("kind") in CONTAINERS) before(sent)?.let { fallen[id] = version to it }
                    remote[id] = JSONObject().put("id", id).put("kind", sent.getString("kind"))
                        .put("share", sent.opt("share") ?: JSONObject.NULL)
                        .put("owner", plain[id]?.owner ?: userId)
                        .put("data", sent.optJSONObject("data") ?: JSONObject())
                        .put("deleted", sent.optBoolean("deleted")).put("version", version)
                        .put("updated", Model.now()).put("updated_by", userId)
                    plain[id]?.let { plain[id] = it.withVersion(version) }
                    if (change == null) return@forEachIndexed
                    if (untouched && change.optBoolean("deleted") == sent.optBoolean("deleted")) pending.remove(change)
                    else { change.put("base", version).put("ancestor", origin(sent)).remove("sent") }
                    return@forEachIndexed
                }
                // Refused: the own version stays until the person decides (card 8c843b1c).
                changed.add(id)
                if (change == null) return@forEachIndexed
                if (change.optBoolean("deleted")) pending.remove(change)
                else if (status == "forbidden" && isForeign(change)) {
                    // Someone else's object that is out of reach: it will never be accepted under this id.
                    rescued += rescue(change)
                    pending.remove(change)
                } else if (untouched) change.put("rejected", status.ifEmpty { "invalid" })
            }
            countRejected()
        }
        var failed: ApiException? = null
        for (id in conflicts) try {
            rescued += resolveConflict(api, id)
            changed.add(id)
        } catch (error: ApiException) { failed = error }        // nothing is lost: the change is still waiting and is tried again
        if (changed.isNotEmpty()) rebuild(changed)
        countRejected()
        saveOrTell()
        finishRescue(rescued)
        if (changed.isNotEmpty()) bump()
        failed?.let { throw it }
        if (synchronized(lock) { nextBatch().isNotEmpty() }) wake.trySend(Unit)
    }

    private var batchLimit = 200

    /** The oldest waiting changes that fit into one request; those the server refused wait for the person. */
    private fun nextBatch(): List<JSONObject> {
        val batch = ArrayList<JSONObject>()
        var size = 0L
        for (change in pending) {
            if (change.has("rejected")) continue
            if (change.optString("kind") != "share" && shareOf(change)?.let { it in history.lostShares && (remote[it]?.optInt("owner") ?: plain[it]?.owner) != userId } == true) continue
            val copy = JSONObject(change.toString())
            size += copy.optJSONObject("data")?.toString()?.length ?: 0
            if (batch.isNotEmpty() && (size > BATCH_BYTES || batch.size >= batchLimit)) break
            batch.add(copy)
        }
        return batch
    }

    private fun isForeign(change: JSONObject): Boolean {
        val id = change.getString("id")
        val owner = remote[id]?.optInt("owner") ?: plain[id]?.owner ?: return false
        return owner != userId
    }

    private val marker get() = tr(" (Konflikt)")

    /** The object was changed meanwhile, by someone else or on another device of mine: put both together, and keep mine as a copy where
     *  that is not possible (card bb77f3d7). Mine leaves the line only in the step that keeps it; if the server does not answer,
     *  everything stays as it is (card 8c843b1c). Returns what [finishRescue] needs. Twin of resolve_conflict in sync.py. */
    private fun resolveConflict(api: Api, id: String): List<Pair<String, String?>> {
        val theirs = try { api.getObject(id) } catch (error: ApiException) {
            if (error.status != 404) throw error
            null        // deleted for us or no longer shared with us
        }
        synchronized(lock) {
            if (over(api)) return emptyList()
            // As it is now, not as it was sent: somebody may have gone on writing.
            val change = pending.firstOrNull { it.getString("id") == id } ?: return emptyList()
            if (theirs == null) {
                val made = rescue(change)
                pending.remove(change)
                remote.remove(id)
                return made
            }
            remote[id] = theirs
            val origin = origin(theirs)
            if (!change.optBoolean("deleted") && Merge.same(origin, origin(change))) {
                pending.remove(change)      // it had arrived, only the answer had not
                return emptyList()
            }
            val sent = change.optJSONArray("sent")?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
            val deletes = change.optBoolean("deleted")
            if (deletes && fingerprint(theirs) !in sent && !onlyMoved(change, theirs)) {
                // Somebody went on writing while it was deleted here: what was written stays (card e83048c3).
                pending.remove(change)
                val other = decrypt(theirs) ?: run { plain.remove(id); return emptyList() }
                plain[id] = other
                for (container in containersOf(other)) bringBack(container)
                return emptyList()
            }
            if (deletes || fingerprint(theirs) in sent || change.optJSONObject("ancestor")?.let { Merge.same(it, origin) } == true) {
                // Mine from before, or a new version number without new content (someone joined the share).
                change.put("base", theirs.optLong("version")).put("ancestor", origin).remove("sent")
                return emptyList()
            }
            val mine = decrypt(pendingAsRemote(change)); val other = decrypt(theirs)
            if (mine == null || other == null) { change.put("rejected", "unreadable"); return emptyList() }
            val kind = change.getString("kind")
            val merged = Merge.merge(kind, ancestor(change), mine.data, other.data, marker.trim())
            // Moving between shares is up to the owner; everyone else follows.
            val moved = other.owner == userId && mine.share != change.optJSONObject("ancestor")?.let { shareOf(it) }
            val share = if (moved) mine.share else other.share
            pending.remove(change)
            plain[id] = other
            if (merged.copy) kept(put(kind, markedCopy(mine.data), mine.share), KEPT)
            if (Merge.same(merged.data, other.data) && share == other.share) return emptyList()
            put(kind, merged.data, share, id)
            return if (share != other.share) listOf(id to other.share) else emptyList()     // their files need the new key
        }
    }

    /** Nothing was written since this deletion, at most the order changed: then it stays deleted. Unknown counts as written. */
    private fun onlyMoved(change: JSONObject, theirs: JSONObject): Boolean {
        val origin = change.optJSONObject("ancestor") ?: return false
        if (Merge.same(origin, origin(theirs))) return true
        if (shareOf(origin) != shareOf(theirs)) return false
        val now = decrypt(theirs)?.takeIf { !it.evicted }?.data ?: return false
        fun words(of: JSONObject) = Merge.canonical(JSONObject(of.toString()).apply { remove("order"); remove("modified") })
        return ancestor(change)?.let { words(it) == words(now) } == true
    }

    /** What a deletion took away (null: unknown). */
    private fun before(change: JSONObject): SyncObject? {
        val data = ancestor(change) ?: return null
        val share = change.optJSONObject("ancestor")?.let { shareOf(it) }
        return SyncObject(change.getString("id"), change.getString("kind"), share, userId, data, false, 0, 0.0, userId)
    }

    private fun containersOf(obj: SyncObject) = when (obj.kind) {
        "card" -> listOf("board", "column"); "column" -> listOf("board"); "item" -> listOf("list"); else -> emptyList()
    }.map { obj.data.optString(it) }.filter { it.isNotEmpty() && it != "null" }

    /** A card whose board or column was deleted with it would be there and nowhere to be seen: the board comes back too, under its own
     *  id. With the lock held. Twin of bring_back in sync.py. */
    private fun bringBack(id: String) {
        if (get(id) != null) return
        val waiting = pending.firstOrNull { it.getString("id") == id }
        val was = waiting?.let { before(it) } ?: fallen[id]?.second ?: return
        fallen.remove(id)
        if (waiting != null) {
            pending.remove(waiting)          // not deleted after all; on the server it still is as it was
            plain[id] = remote[id]?.let { decrypt(it) } ?: was
        } else put(was.kind, was.data, was.share, id)
        for (container in containersOf(was)) bringBack(container)
    }

    /** Save [data], made from [before] in an open editor or dialog, although the object may have changed meanwhile: both are combined
     *  (card bb77f3d7). Returns the object as it is now. */
    fun putOver(id: String, before: JSONObject, data: JSONObject): SyncObject? {
        synchronized(lock) {
            val current = get(id) ?: return null
            if (current.evicted) return null
            val merged = Merge.merge(current.kind, before, data, current.data, marker.trim())
            if (merged.copy) keepCopy(current, data)
            return if (Merge.same(merged.data, current.data)) current else put(current.kind, merged.data, current.share, id)
        }
    }

    /** [data] is a version of [of] that cannot be combined with the present one: it stays beside it. */
    fun keepCopy(of: SyncObject, data: JSONObject) = kept(put(of.kind, markedCopy(data), of.share), KEPT)

    /** The data for the copy that keeps our version, marked in its first line. */
    private fun markedCopy(of: JSONObject): JSONObject {
        val data = JSONObject(of.toString()).put("conflict", true)
        data.remove("day")             // the other one is the note of the day (34ea608b)
        if (data.has("enc")) return data.put("title", data.optString("title") + marker)
        val body = data.optJSONArray("body")
        val block = body?.let { b -> (0 until b.length()).mapNotNull { b.optJSONObject(it) }.firstOrNull { it.opt("x") is String } }
        if (block != null) block.put("x", block.getString("x") + marker)
        else listOf("title", "name", "text").firstOrNull { data.opt(it) is String }?.let { data.put(it, data.getString(it) + marker) }
        return data
    }

    /** What the person should know about copies made meanwhile, oldest first. The screens show and then remove them. */
    val news = MutableStateFlow<List<String>>(emptyList())
    private val KEPT = 0
    private val RESCUED = 1
    private fun kept(copy: SyncObject, why: Int) {
        val title = titleOf(copy)
        val text = if (why == KEPT) tr("Gleichzeitig geändert – deine Fassung liegt zusätzlich als „{title}“ daneben.", "title" to title)
        else tr("Kein Zugriff mehr – deine Fassung liegt als „{title}“ in deinen Notizen.", "title" to title)
        synchronized(news) { news.value = news.value + text }
    }
    fun newsSeen(text: String) = synchronized(news) { news.value = news.value - text }

    private fun titleOf(obj: SyncObject) = if (obj.kind == "note") Model.title(obj)
        else listOf("title", "name", "text").map { obj.data.optString(it) }.firstOrNull { it.isNotEmpty() && it != "null" }.orEmpty()

    // --- changes the server does not take (card 8c843b1c) ---

    /** Text written into an object of someone else that we can no longer change: keep it as a private note. With the lock held, before the
     *  share's key is forgotten. Returns the copy's id and the share its files were in. */
    private fun rescue(change: JSONObject): List<Pair<String, String?>> {
        val mine = decrypt(pendingAsRemote(change)) ?: return emptyList()
        if (mine.deleted) return emptyList()
        val data = mine.data
        val before = ancestor(change)
        val copied: JSONObject
        if (mine.kind == "note") {
            fun content(of: JSONObject) = Merge.canonical(JSONObject().put("body", of.opt("body")).put("enc", of.opt("enc")))
            if (before != null && content(before) == content(data)) return emptyList()
            copied = markedCopy(data).apply { remove("trashed") }
        } else {
            fun JSONObject.text(key: String) = optString(key).takeIf { it != "null" }.orEmpty()
            val fields = TEXT_FIELDS[mine.kind].orEmpty().filter { data.text(it).isNotEmpty() && (before == null || before.text(it) != data.text(it)) }
            if (fields.isEmpty()) return emptyList()
            val title = titleOf(mine)
            val lines = listOf(title + marker) + fields.filter { data.text(it) != title }.flatMap { data.text(it).lines() }
            val body = JSONArray()
            lines.forEachIndexed { index, line -> body.put(JSONObject().put("t", if (index == 0) "title" else "body").put("x", line)) }
            copied = JSONObject().put("body", body).put("conflict", true)
        }
        val made = put("note", copied.put("folder", Model.privateFolder(userId)).put("modified", Model.now()), null)
        kept(made, RESCUED)
        return listOf(made.id to mine.share)
    }

    /** Pictures and files of objects that got another share: encrypt them with its key – over the network, so without the lock. */
    private fun finishRescue(copies: List<Pair<String, String?>>) {
        for ((id, share) in copies) {
            val made = get(id) ?: continue
            val body = made.data.optJSONArray("body") ?: continue
            if ((0 until body.length()).none { body.optJSONObject(it)?.optString("f").orEmpty().isNotEmpty() }) continue
            val data = try { rekeyFiles(SyncObject(made.id, made.kind, share, made.owner, made.data, false, made.version, made.updated, made.updatedBy), made.share) }
                catch (error: Exception) { continue }
            synchronized(lock) {
                val now = get(id)
                if (now != null && Merge.same(now.data, made.data)) put(now.kind, data, now.share, id)
            }
        }
    }

    /** The data this change started from (null: unknown or new). */
    private fun ancestor(change: JSONObject): JSONObject? {
        val origin = change.optJSONObject("ancestor") ?: return null
        val item = pendingAsRemote(change).put("data", origin.optJSONObject("data")).put("share", origin.opt("share")).put("deleted", false)
        return decrypt(item)?.takeIf { !it.evicted }?.data
    }

    class Rejected(val id: String, val title: String, val reason: String)

    private fun countRejected() { rejectedCount.value = synchronized(lock) { pending.count { it.has("rejected") } } }

    fun rejected(): List<Rejected> = synchronized(lock) {
        pending.filter { it.has("rejected") }.map { change -> Rejected(change.getString("id"), plain[change.getString("id")]?.let { titleOf(it) }.orEmpty(), change.getString("rejected")) }
    }

    fun retryRejected() {
        synchronized(lock) { pending.forEach { it.remove("rejected") } }
        countRejected()
        wake.trySend(Unit)
    }

    /** The person gives up the own version: the server's is shown again. */
    fun discardRejected(id: String) {
        synchronized(lock) {
            pending.removeAll { it.getString("id") == id && it.has("rejected") }
            rebuild(setOf(id))
        }
        countRejected()
        persistSoon()
        bump()
    }

    private suspend fun pullLoop() {
        var backoff = 2_000L
        while (scope.isActive) {
            val used = api?.token
            try {
                pullOnce(25)
                stranger.value = false
                backoff = 2_000
            } catch (error: OfflineException) {
                online.value = false
                delay(backoff)
                backoff = (backoff * 2).coerceAtMost(60_000)
            } catch (error: ApiException) {
                if (error.status == 401) { if (!signInAgain(used)) pauseUnknown(); continue }
                delay(10_000)
            } catch (error: Exception) {
                delay(5_000)
            }
        }
    }

    /** Puts a pull's answer into the state, with the lock held. Returns the changed ids and what [finishRescue] needs. */
    private fun takeAnswer(response: JSONObject): Pair<Set<String>, List<Pair<String, String?>>> {
        val ids = mutableSetOf<String>()
        val rescued = mutableListOf<Pair<String, String?>>()
        val objects = response.getJSONArray("objects")
        val earlier = HashMap<String, JSONObject>()
        for (index in 0 until objects.length()) {
            val item = objects.getJSONObject(index)
            // 0: nobody deleted it, it only left a share I am in.
            if (!item.optBoolean("deleted")) fallen.remove(item.getString("id"))
            else if (item.optString("kind") in CONTAINERS && item.optDouble("updated", 0.0) > 0)
                get(item.getString("id"))?.let { fallen[it.id] = item.optLong("version") to it }
            remote.put(item.getString("id"), item)?.let { earlier[it.getString("id")] = it }
            ids.add(item.getString("id"))
        }
        val reported = response.optJSONArray("shares")?.let { a -> (0 until a.length()).map { a.getString(it) }.toSet() } ?: emptySet()
        // After an older backup the server does not know these shares until their owner has sent them again. Until then they stay.
        if (history.lostShares.isNotEmpty()) history = history.copy(lostShares = history.lostShares - reported)
        val member = reported + history.lostShares
        val gone = remote.filter { (_, item) -> item.optInt("owner") != userId && shareOf(item)?.let { it !in member } == true }.keys.toSet()
        // My waiting changes in there would be refused, and the key is about to go (card 8c843b1c).
        for (change in pending.filter { it.getString("id") in gone }) { rescued += rescue(change); pending.remove(change) }
        for (id in gone) { remote.remove(id); ids.add(id) }
        cursor = response.optLong("cursor", cursor)
        response.optJSONArray("users")?.let { a -> users = (0 until a.length()).map { userFrom(a.getJSONObject(it)) } }
        if (ids.isNotEmpty()) rebuild(ids)
        keepFilled(ids.toSet(), earlier)
        countRejected()
        return ids to rescued
    }

    /** Somewhere else a board, column or list was deleted with all that was in it, but something in it was written on here or later:
     *  that stays, so its place stays as well (card e83048c3). What lost its place long ago is left alone. With the lock held. */
    private fun keepFilled(arrived: Set<String>, earlier: Map<String, JSONObject>) {
        if (fallen.isEmpty()) return
        val waiting = pending.filter { !it.optBoolean("deleted") && !it.has("rejected") }.associateBy { it.getString("id") }
        fun written(id: String, gone: Long): Boolean {
            waiting[id]?.let { if (!onlyMoved(it, pendingAsRemote(it))) return true }
            val now = remote[id] ?: return false
            if (now.optLong("version") <= gone) return false
            val was = earlier[id] ?: return true
            // Newer already before this answer: written here. Else compared with what was known: numbers also change when somebody joins.
            return was.optLong("version") > gone || !onlyMoved(JSONObject(was.toString()).put("ancestor", origin(was)).put("base", 0), now)
        }
        for (id in arrived + waiting.keys) {
            val places = containersOf(get(id) ?: continue)
            val gone = places.mapNotNull { fallen[it]?.first }.minOrNull() ?: continue
            if (written(id, gone)) places.forEach { bringBack(it) }
        }
    }

    fun pullOnce(wait: Int = 0) {
        val api = api ?: return
        val (known, seen) = synchronized(lock) { history.epochs to seen() }
        val response = api.pull(cursor, wait, known, seen)
        if (response.has("rewound")) { readAgain(api, response.getLong("rewound"), response.getString("epoch")); return }
        online.value = true
        val (ids, rescued) = synchronized(lock) { if (over(api)) return; knowEpoch(response); takeAnswer(response) }
        val changed = ids.isNotEmpty()
        if (changed) evict()
        saveOrTell()
        finishRescue(rescued)
        if (changed) followMovedShares()   // card 5939587a
        if (changed) bump()
        if (response.optBoolean("more")) pullOnce() else if (history.filesAgain.isNotEmpty() || history.filesLater.isNotEmpty()) sendFilesAgain()
    }

    // ================================================================
    // THE SERVER WENT BACK TO AN OLDER BACKUP (card e7b89296, twin of read_again in sync.py)
    // ================================================================

    /** The highest version this phone has from the server. With the lock held. */
    private fun seen() = maxOf(cursor, remote.values.maxOfOrNull { it.optLong("version") } ?: 0)

    private fun knowEpoch(answer: JSONObject) {
        val epoch = answer.optString("epoch")
        if (epoch.isNotEmpty() && history.epochs.lastOrNull() != epoch) history = history.copy(epochs = (history.epochs - epoch).takeLast(19) + epoch)
    }

    /**
     * Everything up to version [fork] is the same on both sides (0: unknown). What this phone has from after that goes out once more, deletions as well. Where the
     * server was written on meanwhile, both versions stay, and a deletion does not count any more.
     * A note of which only the title is here is not sent: another device may have its text.
     */
    /** Reading everything again is a lot of work: not again and again, whatever the server says. Shorter in the tests. */
    internal var rewindPause = 60_000L
    private var readAgainAt: Long? = null

    private fun readAgain(api: Api, fork: Long, epoch: String) = synchronized(sending) {
        if (readAgainAt?.let { SystemClock.elapsedRealtime() - it < rewindPause } == true) throw ApiException(503, "rewound-again")          // the loops wait and ask later
        val objects = ArrayList<JSONObject>()
        var answer = JSONObject().put("cursor", 0).put("more", true)
        while (answer.optBoolean("more")) {
            answer = api.pull(answer.getLong("cursor"), 0, listOf(epoch), 0)
            if (answer.optString("epoch") != epoch) return          // restarted while reading: the next pull begins anew
            answer.getJSONArray("objects").let { a -> for (index in 0 until a.length()) objects.add(a.getJSONObject(index)) }
        }
        online.value = true
        fun left(item: JSONObject) = item.optDouble("updated", 0.0) == 0.0          // it only left a share of mine
        val kept = HashSet<String>()
        val rescued = synchronized(lock) {
            if (over(api)) return
            val there = objects.filter { !left(it) }.associateBy { it.getString("id") }
            val shares = ArrayList<JSONObject>(); val again = ArrayList<JSONObject>(); val later = HashMap<String, Double>()
            for ((id, ours) in remote.entries.map { it.key to it.value }) {
                val theirs = there[id]
                val change = pending.firstOrNull { it.getString("id") == id }
                val isShare = ours.optString("kind") == "share"
                val mine = ours.optInt("owner") == userId
                val titleOnly = ours.optString("kind") == "note" && !ours.optBoolean("deleted") && decrypt(ours)?.evicted == true
                if (ours.optLong("version") <= fork) continue
                if (theirs == null) {
                    if (ours.optBoolean("deleted")) { remote.remove(id); continue }
                    // The server does not know it. Its number there is gone, and someone else's comes back from its owner.
                    val now = JSONObject(ours, ours.keys().asSequence().toList().toTypedArray()).put("version", 0)
                    remote[id] = now; kept.add(id)
                    if (change != null && change.optBoolean("deleted")) { pending.remove(change); remote.remove(id) }
                    else if (change != null) change.apply { put("base", 0); remove("sent"); if (mine) remove("ancestor") }
                    else if (mine && !titleOnly) (if (isShare) shares else again).add(onceMore(now, 0, null))
                    else if (mine) later[id] = ours.optDouble("updated", 0.0)
                    continue
                }
                if (Merge.same(origin(ours), origin(theirs)) && ours.optBoolean("deleted") == theirs.optBoolean("deleted")) {
                    change?.put("base", theirs.optLong("version"))?.remove("sent")
                    continue
                }
                val older = if (fork > 0) theirs.optLong("version") <= fork else theirs.optDouble("updated") < ours.optDouble("updated")
                val origin = if (theirs.optBoolean("deleted") || !older) null else origin(theirs)
                val base = if (older) theirs.optLong("version") else 0
                if (titleOnly) later[id] = if (older) ours.optDouble("updated", 0.0) else 0.0
                if (change != null) change.put("base", base).put("ancestor", origin).remove("sent")
                else if (ours.optBoolean("deleted")) {
                    if (fork > 0 && older && !theirs.optBoolean("deleted") && !left(ours) && (!isShare || mine)) again.add(JSONObject()
                        .put("id", id).put("kind", ours.getString("kind")).put("share", theirs.opt("share") ?: JSONObject.NULL).put("data", JSONObject())
                        .put("deleted", true).put("base", base).put("updated", ours.optDouble("updated")).put("ancestor", origin))
                } else if (titleOnly || isShare && !mine || !older && ours.optString("kind") !in STRICT_KINDS) continue
                else (if (isShare) shares else again).add(onceMore(ours, base, origin))
            }
            pending.addAll(0, shares + again)
            history = History(listOf(epoch), (kept + history.lostShares).filter { it !in there && remote[it]?.optString("kind") == "share" }.toSet(),
                history.filesAgain + again.filter { !it.optBoolean("deleted") }.map { it.getString("id") }, history.filesLater + later)
            val rescue = takeAnswer(JSONObject(answer.toString()).put("objects", JSONArray(objects.filter { !left(it) || it.getString("id") !in kept }))).second
            rebuild()
            countRejected()
            rescue
        }
        olderBackup.value = true; readAgainAt = SystemClock.elapsedRealtime()
        saveOrTell()
        finishRescue(rescued)
        bump()
        wake.trySend(Unit)
        Unit
    }

    private fun onceMore(ours: JSONObject, base: Long, origin: JSONObject?) = JSONObject()
        .put("id", ours.getString("id")).put("kind", ours.getString("kind")).put("share", ours.opt("share") ?: JSONObject.NULL)
        .put("data", ours.optJSONObject("data") ?: JSONObject()).put("deleted", false).put("base", base).put("updated", ours.optDouble("updated", Model.now()))
        .put("ancestor", origin).apply {
            if (ours.getString("kind") == "share") put("members", JSONArray(
                plain[ours.getString("id")]?.data?.optJSONObject("keys")?.keys()?.asSequence()?.map { it.toInt() }?.filter { it != userId }?.toList().orEmpty()))
        }

    /** Pictures and files from after the backup are missing on the server. Those this phone still has are uploaded again. */
    private fun sendFilesAgain() {
        val asked = api ?: return
        val due = synchronized(lock) {
            history.filesAgain + history.filesLater.filter { (id, written) -> remote[id].let { it == null || it.optLong("version") > 0 && it.optDouble("updated", 0.0) > written } }.keys
        }
        var loaded = false
        for (id in due) {
            var item = get(id)
            if (item?.evicted == true) {          // its text says which files it has
                if (synchronized(lock) { pending.any { it.getString("id") == id } }) continue
                item = try { fetchNote(id) } catch (error: ApiException) { if (error.status == 404 || error.status == 403) continue; throw error }
                loaded = true
                if (item?.evicted == true) continue
            }
            val better = HashMap<String, String>()
            for (reference in item?.let { fileBlocks(it.data) }.orEmpty().map { it.getString("f") }.distinct()) {
                val fileId = reference.substringBefore(":")
                val name = reference.substringAfter(":", fileId)
                if (fileId == "local" || !Attachments.isName(fileId) || !Attachments.isName(name)) continue
                try { asked.download(fileId) } catch (error: ApiException) {
                    if (error.status != 404 && error.status != 403) throw error
                    attachments.get(name)?.let { better[reference] = uploadFile(it, item!!.share) }
                }
            }
            synchronized(lock) {
                if (over(asked)) return
                val now = get(id)
                if (better.isNotEmpty() && now?.evicted == true) return          // put away again meanwhile: the next time
                if (better.isNotEmpty() && now != null && now.share == item?.share)
                    update(id) { data -> for (block in fileBlocks(data)) better[block.getString("f")]?.let { block.put("f", it) } }
                history = history.copy(filesAgain = history.filesAgain - id, filesLater = history.filesLater - id)
            }
            persistSoon()
        }
        if (loaded) evict()
    }

    fun syncNow() {
        try {
            pushOnce()
            pullOnce()
        } catch (error: Exception) {
            online.value = false
        }
    }

    private suspend fun channelLoop() {
        while (scope.isActive) {
            try {
                val list = api?.channels() ?: JSONArray()
                for (index in 0 until list.length()) {
                    val channel = list.getJSONObject(index)
                    if (!seenChannels.add(channel.getString("channel"))) continue
                    // Someone new (e.g. just registered): refresh the list of people first.
                    val from = channel.optInt("from")
                    if (from != 0 && userById(from) == null) try { pullOnce() } catch (error: Exception) { }
                    requests.emit(channel)
                }
            } catch (error: Exception) {
            }
            delay(4_000)
        }
    }

    // ================================================================
    // FILES (encrypted with the key of their container)
    // ================================================================

    fun fetchFile(reference: String, share: String?): ByteArray {
        val fileId = reference.substringBefore(":")
        val name = reference.substringAfter(":", fileId)
        if (!Attachments.isName(fileId) || !Attachments.isName(name)) throw E2E.CryptoError("not a file name")
        if (fileId == "local") {
            val key = keyFor(null) ?: throw E2E.CryptoError("no key")
            return E2E.openBytes(key, File(localFiles, name).readBytes(), name)
        }
        attachments.get(name)?.let { return it }
        val asked = api ?: throw OfflineException("no session")
        val blob = asked.download(fileId)
        val key = keyFor(share) ?: throw E2E.CryptoError("no key")
        return E2E.openBytes(key, blob, name).also { if (!over(asked)) attachments.put(name, it) }
    }

    /** The server takes a file only for a share it knows. A share made a moment ago is still waiting here: every picture in a note shared for
     *  the first time was refused, and nobody could open it any more. */
    private fun sendShare(id: String) {
        repeat(50) {
            if (synchronized(lock) { pending.none { it.getString("id") == id && !it.has("rejected") } }) return
            pushOnce()
        }
    }

    fun uploadFile(content: ByteArray, share: String?, progress: ((Long, Long) -> Unit)? = null) =
        uploadFile(content, share, UUID.randomUUID().toString().replace("-", ""), progress)

    fun uploadFile(content: ByteArray, share: String?, name: String, progress: ((Long, Long) -> Unit)?): String {
        val key = keyFor(share) ?: throw E2E.CryptoError("no key")
        if (server.isEmpty()) {
            // Without a server: keep it (encrypted) on the device.
            localFiles.mkdirs()
            File(localFiles, name).writeBytes(E2E.sealBytes(key, content, name))
            return "local:$name"
        }
        if (share != null) sendShare(share)
        val asked = api ?: throw OfflineException("no session")
        val id = asked.upload(E2E.sealBytes(key, content, name), share, progress)
        if (over(asked)) throw OfflineException("no session")
        attachments.put(name, content)
        return "$id:$name"
    }

    fun launch(block: suspend CoroutineScope.() -> Unit) = scope.launch(block = block)
}

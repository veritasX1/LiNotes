package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.veritasx1.linotes.data.BiometricStore
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.Vault
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject

sealed class Route {
    data object Folders : Route()
    data class NoteList(val key: String, val query: String = "") : Route()
    data class Editor(val noteId: String, val heading: String? = null) : Route()
    data object Lists : Route()
    data class ListDetail(val listId: String) : Route()
    data object Boards : Route()
    data class Board(val boardId: String) : Route()
    data object Plans : Route()
    data class Plan(val planId: String) : Route()
    data object Settings : Route()
    data object People : Route()
    data class Verify(val userId: Int) : Route()
    data class Share(val objectId: String) : Route()
    data object Help : Route()
    data object Licenses : Route()
    data object Connect : Route()

    /** The object shown, if there is one. */
    val shows: String? get() = when (this) {
        is Editor -> noteId; is ListDetail -> listId; is Board -> boardId; is Plan -> planId; is Share -> objectId
        else -> null
    }

    fun saved(): String = when (this) {
        is NoteList -> "notes:$key"; is Editor -> "note:$noteId"; is ListDetail -> "list:$listId"; is Board -> "board:$boardId"; is Plan -> "plan:$planId"
        is Verify -> "verify:$userId"; is Share -> "share:$objectId"
        Settings -> "settings:"; People -> "people:"; Help -> "help:"; Licenses -> "licenses:"; Connect -> "connect:"
        Folders, Lists, Boards, Plans -> ""
    }

    companion object {
        fun from(saved: String): Route? {
            val what = saved.substringAfter(":")
            return when (saved.substringBefore(":")) {
                "notes" -> NoteList(what); "note" -> Editor(what); "list" -> ListDetail(what); "board" -> Board(what); "plan" -> Plan(what)
                "verify" -> what.toIntOrNull()?.let { Verify(it) }; "share" -> Share(what)
                "settings" -> Settings; "people" -> People; "help" -> Help; "licenses" -> Licenses; "connect" -> Connect
                else -> null
            }
        }
    }
}

/** Everything the screens share: sync, navigation per tab, the vault key, toasts. */
class AppState(val sync: SyncEngine, val biometric: BiometricStore? = null) {
    var signedIn by mutableStateOf(sync.restore())
    var tab by mutableIntStateOf(0)
    /** Notes made on this device in this run: dropped when left empty (like Apple). */
    val freshNotes = mutableSetOf<String>()
    val stacks = listOf(
        mutableStateListOf<Route>(Route.Folders),
        mutableStateListOf<Route>(Route.Lists),
        mutableStateListOf<Route>(Route.Boards),
        mutableStateListOf<Route>(Route.Plans),
    )
    var toast by mutableStateOf<String?>(null)
    var deletion by mutableStateOf<Deletion?>(null)
    var undo by mutableStateOf<Undo?>(null)
    /** Observed: when it goes away, open locked notes redraw as locked. */
    var vaultKey by mutableStateOf<ByteArray?>(null)
        private set

    /** Saves the open locked note before the key goes away (set by the editor). */
    var flushLocked: (() -> Unit)? = null
    private var vaultUsed = 0L
    var pickImage: ((ByteArray, String) -> Unit) -> Unit = {}
    var takePhoto: (Place, (ByteArray, String, () -> Unit) -> Unit) -> Unit = { _, _ -> }
    /** Any file to attach: (name, mime, content), or a message if it is too big. */
    var pickFile: ((String, String, ByteArray) -> Unit) -> Unit = {}
    /** Open a decrypted attachment with the app that handles its type. */
    var openFile: (file: java.io.File, mime: String) -> Unit = { _, _ -> }
    /** Show an address in the app for it. */
    var launchLink: (address: String) -> Unit = {}
    /** An unusual address waiting for an answer (see [Links]). */
    var askedLink by mutableStateOf<String?>(null)

    fun openLink(text: String) {
        val address = Links.address(text)
        if (address.isEmpty()) return
        if (Links.isUsual(address)) launchLink(address) else askedLink = address
    }

    /** A photo or file on its way to the server; [progress] goes from 0 to 1. */
    class Upload(val name: String, val target: String?) {
        var progress by mutableFloatStateOf(0f)
        /** Its name in [io.github.veritasx1.linotes.data.Waiting] once it is on the disk. */
        var kept by mutableStateOf<String?>(null)
        /** No room to keep it: it exists only in memory, and this tries again. */
        var again by mutableStateOf<(() -> Unit)?>(null)
    }

    /** Running uploads, shown as progress bars. */
    val uploads = mutableStateListOf<Upload>()

    /** Where an attachment goes: a note ([list] empty), or the "files" or "evidence" of a card; [title] names it in messages. */
    class Place(val to: String, val list: String, val title: String)

    /** Attached (cards 11b3c85b, ee856e8b): first kept on this phone, then sent, in the background of the whole app, not of one screen: leaving
     *  the note or card does not cancel it. [onKept]: the file it came from may go. [done] gets the reference on the main thread: an open
     *  editor can put it where the cursor is; otherwise it goes to the end of the note. */
    fun attach(place: Place, mime: String, bytes: ByteArray, block: JSONObject, onKept: () -> Unit = {}, done: (String) -> Unit = {}) {
        val item = Upload(place.title, "${place.to}/${place.list}")
        uploads.add(item)
        sync.launch {
            val kept = try { sync.waiting.keep(place.title, mime, place.to, place.list, block, bytes) } catch (error: Exception) {
                withContext(Dispatchers.Main) { item.again = { uploads.remove(item); attach(place, mime, bytes, block, onKept, done) } }
                return@launch
            }
            onKept()
            try {
                withContext(Dispatchers.Main) { item.kept = kept.name }
                // 100 % only once the server has it (it still stores the file after the last byte).
                sync.waiting.send(kept, { sent, total -> item.progress = minOf(sent.toFloat() / total, 0.99f) }) { reference ->
                    kotlinx.coroutines.runBlocking(Dispatchers.Main) { done(reference) }
                }
            } catch (error: Exception) {
                withContext(Dispatchers.Main) {
                    showToast(tr("„{name}“ ist noch nicht auf dem Server. Auf diesem Gerät ist die Datei noch da.", "name" to place.title) +
                        if (error is io.github.veritasx1.linotes.data.OfflineException) "" else " " + errorText(error))
                }
            } finally {
                withContext(Dispatchers.Main) { uploads.remove(item) }
            }
        }
    }

    /** What a photo or file looks like in its note or card, still without its place on the server. */
    fun blockFor(place: Place, mime: String, bytes: ByteArray, photo: Boolean): JSONObject = when {
        place.list.isEmpty() && photo -> JSONObject().put("t", "image")
        else -> JSONObject().put("n", place.title).put("m", mime).put("b", bytes.size).apply {
            if (place.list.isEmpty()) put("t", "file")
            if (place.list == "evidence") put("h", sha256(bytes)).put("at", Model.now()).put("by", sync.userId)
        }
    }

    /** Looked at or listened to before it is on the server. */
    fun lookAt(item: io.github.veritasx1.linotes.data.Waiting.Item) {
        sync.launch {
            val look = try { sync.waiting.content(item)?.let { LookFile(sync.attachments.show(item.name, nameOf(item), it), item.mime) } } catch (error: java.io.IOException) { null }
            withContext(Dispatchers.Main) { if (look != null) quickLook = look else showToast(tr("„{name}“ ließ sich nicht lesen.", "name" to item.title)) }
        }
    }
    private fun nameOf(item: io.github.veritasx1.linotes.data.Waiting.Item) =
        if ('.' in item.title) item.title else item.title + "." + (android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(item.mime) ?: "jpg")

    /** The attachment shown in the quick look (null: closed). */
    private var looking by mutableStateOf<LookFile?>(null)
    /** The readable copy of an attachment is there only as long as it is looked at. */
    var quickLook: LookFile?
        get() = looking
        set(value) { val before = looking; looking = value; if (before != null && before.file != value?.file) sync.attachments.close(before.file) }

    // Platform hooks, filled in by MainActivity.
    var authenticate: (title: String, done: (Boolean) -> Unit) -> Unit = { _, done -> done(false) }
    var saveDocument: (name: String, content: ByteArray, done: (Boolean) -> Unit) -> Unit = { _, _, done -> done(false) }
    var openDocument: (done: (ByteArray?) -> Unit) -> Unit = { it(null) }
    var requestCamera: (done: (Boolean) -> Unit) -> Unit = { it(false) }
    var requestMicrophone: (done: (Boolean) -> Unit) -> Unit = { it(false) }
    var shareFile: (file: java.io.File, mime: String, title: String) -> Unit = { _, _, _ -> }

    /** Offer to save the key file (right after creating an account). */

    /** Incoming link and verification requests (shown as dialogs). */
    val incoming = mutableStateListOf<JSONObject>()

    /** Set while the QR scanner is open; receives the scanned text. */
    var scanner by mutableStateOf<((String) -> Unit)?>(null)

    fun scanQr(onResult: (String) -> Unit) {
        requestCamera { granted ->
            if (granted) scanner = onResult else toastLater(tr("Ohne Kamerazugriff kann kein QR-Code gescannt werden."))
        }
    }

    val stack get() = stacks[tab]
    val route: Route get() = stack.last()

    fun push(route: Route) {
        stack.add(route)
    }

    fun pop(): Boolean {
        if (stack.size <= 1) return false
        stack.removeAt(stack.lastIndex)
        return true
    }

    /** After signing out nothing of the old account is open any more; whoever signs in begins at the overview. */
    fun signOut() {
        sync.signOut()
        lockAll()
        for (stack in stacks) while (stack.size > 1) stack.removeAt(stack.lastIndex)
        tab = 0
        freshNotes.clear(); incoming.clear(); quickLook = null
        signedIn = false
    }

    /** What is open, per tab – only which screen and ids. Android keeps it while the app is ended in the background (card 9250058b). */
    fun whereabouts(): ArrayList<String> = ArrayList(listOf("$tab") + stacks.map { stack -> org.json.JSONArray(stack.drop(1).map { it.saved() }).toString() })

    /** True once a window was open: then everything is still here, and nothing has to be brought back. */
    var entered = false

    fun restoreWhereabouts(saved: List<String>) {
        if (!signedIn) return
        for ((stack, text) in stacks.zip(saved.drop(1))) {
            val routes = org.json.JSONArray(text)
            for (i in 0 until routes.length()) stack.add(Route.from(routes.getString(i))?.takeIf { it.shows?.let { id -> sync.get(id) != null } ?: true } ?: break)
        }
        tab = saved.first().toInt().coerceIn(stacks.indices)
    }

    fun openTab(index: Int) {
        // Tapping the active tab again returns to its first screen, like on iOS.
        if (index == tab) while (stacks[index].size > 1) stacks[index].removeAt(stacks[index].lastIndex)
        tab = index
    }

    suspend fun showToast(text: String) {
        toast = text
        try {
            delay(2600)
        } finally {
            // Also when the screen that showed it goes away meanwhile.
            if (toast == text) toast = null
        }
    }

    /** Changes something from a list or menu and says [done] only when it is done. Of a note perhaps only the title is here: then its
     *  content comes from the server first, and if that fails, nothing is changed and that is said (fcd46610). */
    fun change(id: String, done: String? = null, edit: (org.json.JSONObject) -> Unit) {
        val now = sync.get(id) ?: return
        if (!now.evicted && sync.update(id, edit) != null) { done?.let { toastLater(it) }; return }
        sync.launch { (try { sync.change(id, edit); done } catch (error: Exception) { errorText(error) })?.let { toastLater(it) } }
    }

    fun toastLater(text: String) {
        sync.launch { withContext(Dispatchers.Main) { showToast(text) } }
    }

    // --- locked notes ------------------------------------------

    fun vaultObject() = sync.get("vault-${sync.userId}")

    fun hasVault() = vaultObject() != null

    fun touchVault() {
        if (vaultKey != null) vaultUsed = System.currentTimeMillis()
    }

    fun checkAutoLock() {
        // Like Apple: an unlocked note stays open for a few minutes of inactivity.
        if (vaultKey != null && System.currentTimeMillis() - vaultUsed > 5 * 60 * 1000) lockAll()
    }

    fun lockAll() {
        if (vaultKey != null) {
            flushLocked?.invoke()
            quickLook = null        // it may be out of a locked note
        }
        vaultKey = null
    }

    @Volatile private var changingVault = false
    private var locking = false

    /** Another device changed the notes password: what is open is saved and locked, and the new one is asked for. */
    fun lockOutdated() {
        val key = vaultKey ?: return
        val vault = vaultObject() ?: return
        if (changingVault || locking || Vault.checkKey(vault.data, key)) return
        sync.keepSpare(key)          // what was written with it and is on its way
        locking = true          // saving the open note comes back here
        try { lockAll() } finally { locking = false }
        toastLater(tr("Das Notizen-Passwort wurde auf einem anderen Gerät geändert. Entsperre deine Notizen mit dem neuen."))
    }

    val biometricEnabled: Boolean get() = biometric?.enabled == true

    /** Keep the vault key behind fingerprint / PIN / pattern (needs the vault unlocked). */
    fun enableBiometric(done: (Boolean) -> Unit) {
        val key = vaultKey ?: return done(false)
        val store = biometric ?: return done(false)
        authenticate(tr("Entsperren mit Fingerabdruck, PIN oder Muster einschalten")) { ok ->
            val stored = ok && try { store.store(key, vaultObject()?.id.orEmpty()); true } catch (error: Exception) { false }
            done(stored)
        }
    }

    fun disableBiometric() {
        biometric?.clear()
    }

    fun unlockWithBiometric(done: (Boolean) -> Unit) {
        val store = biometric?.takeIf { it.enabled } ?: return done(false)
        authenticate(tr("Gesperrte Notizen öffnen")) { ok ->
            if (!ok) return@authenticate done(false)
            val key = try { store.load() } catch (error: Exception) { null }
            val vault = vaultObject()
            if (key == null || vault == null || !Vault.checkKey(vault.data, key)) {
                // The notes password changed or the phone's lock was reset.
                store.clear()
                toastLater(tr("Bitte einmal das Notizen-Passwort eingeben."))
                return@authenticate done(false)
            }
            vaultKey = key
            touchVault()
            done(true)
        }
    }

    fun createVault(password: String, hint: String) {
        require(password.length >= Vault.MIN_LENGTH) { "password too short" }
        val (data, key) = Vault.create(password, hint)
        sync.put("vault", data, null, "vault-${sync.userId}")
        vaultKey = key
        touchVault()
    }

    /** Throws Vault.WrongPassword. Slow (key derivation): call off the main thread. */
    fun unlock(password: String) {
        val vault = vaultObject() ?: throw Vault.WrongPassword()
        val key = Vault.unlock(vault.data, password)
        sync.sealAnew(key)
        vaultKey = key
        touchVault()
    }

    /** Throws Vault.WrongPassword, or NotDone when it stays as it was. Slow: call off the main thread. */
    fun changeVaultPassword(old: String, new: String, hint: String): Int {
        require(new.length >= Vault.MIN_LENGTH) { "password too short" }          // whoever calls: a slip would lock the notes for ever (f70ba693)
        if (!hasVault()) return 0
        changingVault = true
        try {
            val (key, count) = sync.changeVault(old, new, hint)
            disableBiometric()
            vaultKey = key
            touchVault()
            return count
        } finally { changingVault = false }
    }

    /** What is in a locked note, also one that still has the key of an earlier password. Throws when it cannot be opened. */
    fun openLocked(note: JSONObject) = Vault.openBody(vaultKey ?: throw Vault.WrongPassword(), note.getJSONObject("enc"), vaultObject()?.data)

    fun ensureDefaults() = Model.ensureDefaults(sync)
}

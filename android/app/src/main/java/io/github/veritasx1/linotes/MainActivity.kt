package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.i18n.tr

import android.content.Intent
import android.os.Bundle
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.Route
import io.github.veritasx1.linotes.ui.newNote
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/** The server takes 25 MB including encryption (as on Ubuntu). */
const val MAX_ATTACHMENT = 24 * 1024 * 1024

class MainActivity : FragmentActivity() {

    private lateinit var state: AppState
    private var pendingImage: ((ByteArray, String) -> Unit)? = null

    private val picker = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val callback = pendingImage ?: return@registerForActivityResult
        pendingImage = null
        if (uri == null) return@registerForActivityResult
        val mime = contentResolver.getType(uri) ?: "image/jpeg"
        // Read in the background: photos from a cloud gallery can take a while.
        readInBackground({ contentResolver.openInputStream(uri)?.use { it.readBytes() } }) { bytes ->
            if (bytes != null) callback(bytes, mime) else state.toastLater(tr("Das Foto ließ sich nicht lesen."))
        }
    }

    private fun <T> readInBackground(read: () -> T?, done: (T?) -> Unit) {
        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) { try { read() } catch (error: Exception) { null } }
            done(result)
        }
    }

    // Attachments (like Apple: PDFs and other files): name and size come from the provider.
    private var pendingFile: ((String, String, ByteArray) -> Unit)? = null
    private val filePicker = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val callback = pendingFile ?: return@registerForActivityResult
        pendingFile = null
        if (uri == null) return@registerForActivityResult
        var name = tr("Datei")
        var size = -1L
        contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                cursor.getColumnIndex(android.provider.OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let { name = cursor.getString(it) ?: name }
                cursor.getColumnIndex(android.provider.OpenableColumns.SIZE).takeIf { it >= 0 }?.let { if (!cursor.isNull(it)) size = cursor.getLong(it) }
            }
        }
        if (size > MAX_ATTACHMENT) {
            state.toastLater(tr("„{name}“ ist zu groß (höchstens {value} MB).", "name" to name, "value" to (MAX_ATTACHMENT / 1024 / 1024)))
            return@registerForActivityResult
        }
        val mime = contentResolver.getType(uri) ?: "application/octet-stream"
        readInBackground({ contentResolver.openInputStream(uri)?.use { it.readBytes() } }) { bytes ->
            if (bytes == null || bytes.size > MAX_ATTACHMENT) {
                state.toastLater(if (bytes == null) tr("„{name}“ ließ sich nicht lesen.", "name" to name) else tr("„{name}“ ist zu groß (höchstens {value} MB).", "name" to name, "value" to (MAX_ATTACHMENT / 1024 / 1024)))
            } else callback(name, mime, bytes)
        }
    }

    // Photo straight from the camera: the camera app writes into a file we hand it.
    private var pendingPhoto: Pair<java.io.File, (ByteArray, String, () -> Unit) -> Unit>? = null
    private val ui get() = getSharedPreferences("ui", MODE_PRIVATE)
    private val photo = registerForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        // Android may have ended LiNotes, or built this window anew, while the camera was open: the place was written down (card ee856e8b).
        val noted = ui.getString(SyncEngine.CAMERA_FILE, null)
        val place = ui.getString(SyncEngine.CAMERA_PLACE, null)?.let { JSONObject(it) }
        val file = pendingPhoto?.first ?: java.io.File(java.io.File(cacheDir, "photos"), noted ?: return@registerForActivityResult)
        val callback: (ByteArray, String, () -> Unit) -> Unit = pendingPhoto?.second ?: { bytes, mime, onKept ->
            if (place != null && state.signedIn) AppState.Place(place.getString("to"), place.getString("list"), place.getString("title")).let {
                state.attach(it, mime, bytes, state.blockFor(it, mime, bytes, photo = true), onKept)
            }
        }
        pendingPhoto = null
        fun over() { file.delete(); ui.edit().remove(SyncEngine.CAMERA_FILE).remove(SyncEngine.CAMERA_PLACE).apply() }
        if (taken && file.length() > 0) readInBackground({ file.readBytes() }) { bytes ->
            if (bytes != null) callback(bytes, "image/jpeg") { over() } else state.toastLater(tr("Das Foto ließ sich nicht lesen."))
        } else over()
    }

    private var pendingSave: Pair<ByteArray, (Boolean) -> Unit>? = null
    private var pendingOpen: ((ByteArray?) -> Unit)? = null
    private var pendingCamera: ((Boolean) -> Unit)? = null
    private var pendingMicrophone: ((Boolean) -> Unit)? = null

    private val saver = registerForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val (content, done) = pendingSave ?: return@registerForActivityResult
        pendingSave = null
        done(uri != null && try {
            contentResolver.openOutputStream(uri, "wt")?.use { it.write(content) } != null
        } catch (error: Exception) {
            false
        })
    }

    private val opener = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val done = pendingOpen ?: return@registerForActivityResult
        pendingOpen = null
        done(uri?.let { try { contentResolver.openInputStream(it)?.use { input -> input.readBytes() } } catch (error: Exception) { null } })
    }

    private val notificationPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) io.github.veritasx1.linotes.ui.Mentions.check(this, state)
    }

    private val camera = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        pendingCamera?.invoke(granted)
        pendingCamera = null
    }
    private val microphone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        pendingMicrophone?.invoke(granted)
        pendingMicrophone = null
    }

    private fun authenticate(title: String, done: (Boolean) -> Unit) {
        val allowed = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R)
            BiometricManager.Authenticators.BIOMETRIC_STRONG or BiometricManager.Authenticators.DEVICE_CREDENTIAL
        else BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL
        if (BiometricManager.from(this).canAuthenticate(allowed) != BiometricManager.BIOMETRIC_SUCCESS) {
            state.toastLater(tr("Auf diesem Handy ist keine Displaysperre eingerichtet."))
            return done(false)
        }
        val prompt = BiometricPrompt(this, ContextCompat.getMainExecutor(this), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) = done(true)
            override fun onAuthenticationError(errorCode: Int, errString: CharSequence) = done(false)
        })
        prompt.authenticate(BiometricPrompt.PromptInfo.Builder().setTitle(title)
            .setSubtitle(tr("Fingerabdruck, Gesicht, PIN oder Muster")).setAllowedAuthenticators(allowed).build())
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val app = application as LiNotesApplication
        state = app.state
        state.pickImage = { callback ->
            pendingImage = callback
            picker.launch("image/*")
        }
        state.takePhoto = { place, callback ->
            // The app declares the camera permission (QR codes), so the camera app needs it granted too.
            state.requestCamera { granted ->
                if (!granted) state.toastLater(tr("LiNotes darf die Kamera nicht benutzen. Erlaube es in den Einstellungen deines Handys."))
                else {
                    val file = java.io.File(java.io.File(cacheDir, "photos").apply { mkdirs() }, "foto-${System.currentTimeMillis()}.jpg")
                    pendingPhoto = file to callback
                    ui.edit().putString(SyncEngine.CAMERA_FILE, file.name)
                        .putString(SyncEngine.CAMERA_PLACE, JSONObject().put("to", place.to).put("list", place.list).put("title", place.title).toString()).commit()
                    photo.launch(androidx.core.content.FileProvider.getUriForFile(this, "$packageName.files", file))
                }
            }
        }
        state.pickFile = { callback ->
            pendingFile = callback
            filePicker.launch(arrayOf("*/*"))
        }
        state.launchLink = { address ->
            // Not everything has an app, and Android refuses file addresses altogether.
            if (runCatching { startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(address))) }.isFailure)
                state.toastLater(tr("Keine App zum Öffnen von „{name}“.", "name" to address.take(80)))
        }
        state.openFile = { file, mime ->
            val uri = androidx.core.content.FileProvider.getUriForFile(this, "$packageName.files", state.sync.attachments.give(file))
            val intent = android.content.Intent(android.content.Intent.ACTION_VIEW).setDataAndType(uri, mime)
                .addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
            try {
                startActivity(android.content.Intent.createChooser(intent, file.name))
            } catch (error: android.content.ActivityNotFoundException) {
                state.toastLater(tr("Keine App zum Öffnen von „{name}“.", "name" to file.name))
            }
        }
        state.authenticate = { title, done -> authenticate(title, done) }
        state.saveDocument = { name, content, done ->
            pendingSave = content to done
            saver.launch(name)
        }
        state.openDocument = { done ->
            pendingOpen = done
            opener.launch(arrayOf("*/*"))
        }
        state.shareFile = { file, mime, title ->
            val uri = androidx.core.content.FileProvider.getUriForFile(this, "$packageName.files", state.sync.attachments.give(file))
            val send = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri)
                .putExtra(Intent.EXTRA_SUBJECT, title).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            startActivity(Intent.createChooser(send, title))
        }
        state.requestCamera = { done ->
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) done(true)
            else {
                pendingCamera = done
                camera.launch(Manifest.permission.CAMERA)
            }
        }
        state.requestMicrophone = { done ->
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) done(true)
            else {
                pendingMicrophone = done
                microphone.launch(Manifest.permission.RECORD_AUDIO)
            }
        }
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                state.checkAutoLock()
                if (state.signedIn) {
                    state.sync.launch {
                        try { state.sync.syncNow() } catch (error: Exception) { }
                        withContext(Dispatchers.Main) { state.ensureDefaults() }
                        state.sync.evict()
                    }
                    state.sync.start()
                }
            }

            override fun onStop(owner: LifecycleOwner) {
                // Like Apple: leaving the app or switching the screen off locks the notes
                // (the open locked note is saved first, then pushed below).
                state.lockAll()
                state.sync.launch { try { state.sync.pushOnce() } catch (error: Exception) { } }
                state.sync.stop()
            }
        })
        if (savedInstanceState == null) {
            if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0) {          // c46b2541: from the recent apps the same request comes again
                handleShare(intent)
                handleNewNote(intent)
                handleToday(intent)
                handleOpenNote(intent)
            }
        } else if (!state.entered) savedInstanceState.getStringArrayList(WHEREABOUTS)?.let { state.restoreWhereabouts(it) }   // ended in the background; the intent is done already
        state.entered = true
        setContent { LiNotesApp(state) }
        // @-mentions arrive as notifications (Android 13+ asks once, only if something is shared).
        if (Build.VERSION.SDK_INT >= 33 && state.signedIn &&
            ContextCompat.checkSelfPermission(this, android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED &&
            state.sync.all("note").any { it.share != null }) {
            notificationPermission.launch(android.Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putStringArrayList(WHEREABOUTS, state.whereabouts())
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShare(intent)
        handleNewNote(intent)
        handleToday(intent)
        handleOpenNote(intent)
    }

    /** A tapped notification (e.g. an @-mention) opens its note. */
    private fun handleOpenNote(intent: Intent?) {
        if (intent?.action != ACTION_OPEN_NOTE || !state.signedIn) return
        val noteId = intent.getStringExtra(EXTRA_NOTE) ?: return
        intent.action = null
        if (state.sync.get(noteId) == null) return
        state.tab = 0
        state.push(io.github.veritasx1.linotes.ui.Route.Editor(noteId))
    }

    /** Quick note from the tile in the quick settings or the app shortcut. */
    private fun handleNewNote(intent: Intent?) {
        if (intent?.action != ACTION_NEW_NOTE || !state.signedIn) return
        state.tab = 0
        newNote(state, null)
        intent.action = null
    }

    /** The note for today from the app shortcut. */
    private fun handleToday(intent: Intent?) {
        if (intent?.action != ACTION_TODAY || !state.signedIn) return
        state.tab = 0
        io.github.veritasx1.linotes.ui.openToday(state)
        intent.action = null
    }

    companion object {
        private const val WHEREABOUTS = "whereabouts"
        const val ACTION_TODAY = "io.github.veritasx1.linotes.TODAY"
        const val ACTION_NEW_NOTE = "io.github.veritasx1.linotes.NEW_NOTE"
        const val ACTION_OPEN_NOTE = "io.github.veritasx1.linotes.OPEN_NOTE"
        const val EXTRA_NOTE = "note"
    }

    /** Text shared from another app becomes a new note. */
    private fun handleShare(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND || !state.signedIn) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
        val subject = intent.getStringExtra(Intent.EXTRA_SUBJECT)
        val lines = text.lines()
        val body = JSONArray()
        body.put(JSONObject().put("t", "title").put("x", subject ?: lines.first()))
        (if (subject != null) lines else lines.drop(1)).forEach { body.put(JSONObject().put("t", "body").put("x", it)) }
        val sync = state.sync
        val now = Model.now()
        val note = sync.put("note", JSONObject().put("folder", Model.privateFolder(sync.userId)).put("body", body)
            .put("created", now).put("modified", now))
        state.tab = 0
        state.push(Route.Editor(note.id))
        intent.action = null
    }
}

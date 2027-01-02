package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.logged

import android.graphics.Bitmap
import android.view.ViewGroup
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import io.github.veritasx1.linotes.data.Keep
import io.github.veritasx1.linotes.data.LinkPreview
import io.github.veritasx1.linotes.data.Marks
import io.github.veritasx1.linotes.data.Merge
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.data.Vault
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

@Composable
fun EditorScreen(state: AppState, noteId: String, revision: Long, heading: String? = null) {
    val colors = palette
    val sync = state.sync
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val note = remember(revision, noteId) { sync.get(noteId) }
    var unlockedRevision by remember { mutableIntStateOf(0) }
    var showFormat by remember { mutableStateOf(false) }
    var showMenu by remember { mutableStateOf(false) }
    var moving by remember { mutableStateOf(false) }
    var erasing by rememberSaveable { mutableStateOf(false) }
    var locking by remember { mutableStateOf<Boolean?>(null) }
    var styleTick by remember { mutableIntStateOf(0) }
    var sortChecked by remember { mutableStateOf(false) }
    var keepChoice by remember { mutableStateOf(false) }
    var loadFailed by remember { mutableStateOf(false) }
    var photoMenu by remember { mutableStateOf(false) }
    var linkMenu by remember { mutableStateOf<JSONObject?>(null) }
    // Footnotes (Profi-Funktion): the list under the note, tapping a number, adding one.
    var footnotes by remember(noteId) { mutableStateOf<List<String>>(emptyList()) }
    var footnoteMenu by remember { mutableStateOf<FootnoteSpan?>(null) }
    var footnoteEdit by remember { mutableStateOf<FootnoteSpan?>(null) }
    var footnoteNew by rememberSaveable { mutableStateOf(false) }
    var footnoteAt by rememberSaveable { mutableIntStateOf(0) }      // the window made anew puts the cursor at the start
    var recording by remember { mutableStateOf(false) }
    // The table being edited (its block as it is in the note).
    var tableEditing by remember { mutableStateOf<JSONObject?>(null) }
    var mathEditing by remember { mutableStateOf<JSONObject?>(null) }
    val player = remember(noteId) { AudioPlayer() }
    DisposableEffect(noteId) { onDispose { player.stop() } }
    // Text typed after ">>" while the note choice is shown (null: no choice open).
    var linkQuery by remember { mutableStateOf<String?>(null) }
    val scrollState = rememberScrollState()
    var aliasing by rememberSaveable { mutableStateOf(false) }
    var outline by remember { mutableStateOf<List<Triple<Int, Int, String>>?>(null) }
    var marking by remember { mutableStateOf<List<Triple<Int, Int, String>>?>(null) }
    var viewportHeight by remember { mutableIntStateOf(0) }
    var editorTop by remember { mutableStateOf(0f) }
    val density = androidx.compose.ui.platform.LocalDensity.current

    // Content that only lives on the server is fetched when the note opens.
    DisposableEffect(noteId) {
        sync.openNote = noteId
        sync.markOpened(noteId)
        onDispose { if (sync.openNote == noteId) sync.openNote = null; sync.markOpened(noteId) }
    }
    LaunchedEffect(noteId, note?.evicted) {
        if (note?.evicted == true) {
            loadFailed = withContext(Dispatchers.IO) { try { sync.fetchNote(noteId) == null } catch (error: Exception) { true } }
        }
    }

    // Leaving the note (back arrow, back gesture, tab switch) closes the keyboard; the
    // editor is a platform EditText, so Compose would leave it open on the list.
    val hostView = LocalView.current
    DisposableEffect(noteId) {
        onDispose {
            val input = context.getSystemService(android.content.Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
            input.hideSoftInputFromWindow(hostView.windowToken, 0)
        }
    }

    if (note == null) {
        LaunchedEffect(Unit) { state.pop() }
        return
    }
    val locked = note.data.has("enc")
    val trashed = note.data.has("trashed")

    val editorColors = EditorColors(
        label = colors.label.toArgb(), secondary = colors.secondary.toArgb(), tertiary = colors.tertiary.toArgb(),
        accent = colors.accent.toArgb(), highlight = colors.highlight.toArgb(), accentText = colors.accentText.toArgb(),
    )
    val editor = remember(noteId, colors.dark) {
        RichEditor(context, editorColors) { fileId, done ->
            scope.launch {
                val bitmap: Bitmap? = withContext(Dispatchers.IO) {
                    try {
                        val bytes = sync.fetchFile(fileId, sync.get(noteId)?.share)
                        RichEditor.decodeImage(bytes).also { if (it == null) logged("Picture not readable, ${bytes.size} bytes") }
                    } catch (error: Exception) {
                        logged("Picture not loaded", error)
                        null
                    }
                }
                done(bitmap)
            }
        }.apply {
            layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            // Text size from the settings (per device), on top of the system font size.
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 17f * io.github.veritasx1.linotes.data.TEXT_SIZES[sync.textSize].first)
            // Justified text and German hyphenation, per device (settings → Darstellung).
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                justificationMode = if (sync.justify) android.text.Layout.JUSTIFICATION_MODE_INTER_WORD else android.text.Layout.JUSTIFICATION_MODE_NONE
            }
            justified = sync.justify
            textLocale = java.util.Locale.getDefault()
            hyphenationFrequency = if (sync.hyphenate) android.text.Layout.HYPHENATION_FREQUENCY_FULL else android.text.Layout.HYPHENATION_FREQUENCY_NONE
            breakStrategy = if (sync.justify || sync.hyphenate) android.text.Layout.BREAK_STRATEGY_HIGH_QUALITY else android.text.Layout.BREAK_STRATEGY_SIMPLE
        }
    }
    // The playing recording's card follows the player (position, pause) and goes back when it stops.
    var shownAudio by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(player.playing) {
        shownAudio?.let { if (it != player.playing) editor.showAudio(it, null) }
        shownAudio = player.playing
        val id = player.playing ?: return@LaunchedEffect
        while (player.playing == id) {
            player.update()
            editor.showAudio(id, RichEditor.AudioView(!player.paused, player.position, player.length))
            delay(250)
        }
    }
    val loadedBlocks = remember(noteId) { mutableStateOf<String?>(null) }
    /** The same as the editor gives it back when nothing was typed. */
    val shown = remember(noteId) { mutableStateOf<List<JSONObject>>(emptyList()) }
    // "Erika hat geändert · 05:45 – die Änderungen sind markiert." (changes by others)
    var activityNote by remember(noteId) { mutableStateOf<String?>(null) }

    fun currentBody(): JSONArray? {
        val current = sync.get(noteId) ?: return null
        if (current.evicted) return null
        if (current.data.has("enc")) {
            if (state.vaultKey == null) return null
            return try { state.openLocked(current.data) } catch (error: Exception) { null }
        }
        return Model.blocks(current)
    }

    /** Puts these blocks into the editor and remembers what it makes of them; the cursor stays where it was. */
    fun show(blocks: JSONArray) {
        val cursor = editor.selectionStart
        loadedBlocks.value = blocks.toString()
        editor.load((0 until blocks.length()).map { blocks.getJSONObject(it) })
        shown.value = editor.toBlocks()
        if (cursor > 0) editor.setSelection(cursor.coerceAtMost(editor.text?.length ?: 0))
    }

    fun save() {
        val current = sync.get(noteId) ?: return
        if (current.data.has("trashed") || current.evicted) return
        if (current.data.has("enc") && state.vaultKey == null) return
        val typed = editor.toBlocks()
        var blocks = JSONArray(typed)
        if (blocks.toString() == JSONArray(shown.value).toString()) return
        val before = JSONArray(loadedBlocks.value ?: return)
        val now = currentBody()
        if (now == null) {
            // It cannot be opened any more with the key used here: the notes password was changed on another device (card 2ab6d7bd). What was
            // typed stays as a copy, sealed with the key from before, which the new password opens too (frueher).
            if (current.data.has("enc")) {
                val mine = Merge.untouched(before, shown.value, typed)
                sync.keepCopy(current, JSONObject(current.data.toString()).put("modified", Model.now())
                    .put("enc", Vault.sealBody(state.vaultKey ?: return, mine)).put("title", Model.blocksTitle(mine)))
                shown.value = typed
                state.vaultKey?.let(sync::keepSpare)
                state.lockOutdated()
                if (state.vaultKey != null) state.lockAll()      // the password is the same: this note is damaged
            }
            return
        }
        var copy: JSONArray? = null
        if (Merge.canonical(now) != Merge.canonical(before)) {
            // Changed elsewhere while someone was typing here: put both together (card bb77f3d7). What cannot be combined stays as
            // a copy of the note with the text typed here.
            val mine = Merge.untouched(before, shown.value, typed)
            val merged = Merge.merge("note", JSONObject().put("body", before), JSONObject().put("body", mine), JSONObject().put("body", now), "")
            if (merged.copy) copy = mine
            blocks = merged.data.getJSONArray("body")
            show(blocks)
        } else {
            loadedBlocks.value = blocks.toString()
            shown.value = typed
        }
        copy?.let { mine ->
            val data = JSONObject(current.data.toString()).put("modified", Model.now())
            if (data.has("enc")) data.put("enc", Vault.sealBody(state.vaultKey ?: return, mine)).put("title", Model.blocksTitle(mine)) else data.put("body", mine)
            sync.keepCopy(current, data)
        }
        val data = JSONObject(current.data.toString()).put("modified", Model.now())
        if (data.has("enc")) {
            val key = state.vaultKey ?: return
            data.put("enc", Vault.sealBody(key, blocks)).put("title", Model.blocksTitle(blocks))
            state.touchVault()
        } else {
            data.put("body", blocks)
        }
        sync.putOver(noteId, current.data, data)
        sync.get(noteId)?.let { sync.rememberSeen(it, blocks) }
    }

    // Locking (timeout, app in background, "lock now") saves the open note first.
    DisposableEffect(noteId) {
        state.flushLocked = { if (sync.get(noteId)?.data?.has("enc") == true) save() }
        onDispose { state.flushLocked = null }
    }

    /** Move the heading [place] of the outline to the top of the screen. */
    fun toHeading(place: Int, opening: Boolean = false) {
        val start = editor.showHeading(place) ?: return
        scope.launch {
            // A note just opened, or a section just unfolded, is measured first: until then there is nowhere to go.
            var frames = 0
            do androidx.compose.runtime.withFrameNanos { } while (++frames < 60 &&
                (!editor.isLaidOut || editor.isLayoutRequested || editor.layout.let { it == null || editor.height < it.height }))
            androidx.compose.runtime.withFrameNanos { }
            val layout = editor.layout ?: return@launch
            val top = (editorTop + editor.totalPaddingTop + layout.getLineTop(layout.getLineForOffset(start.coerceAtMost(layout.text.length)))).toInt()
            val target = (top - 12 * density.density).toInt().coerceAtLeast(0)
            if (opening) scrollState.scrollTo(target) else scrollState.animateScrollTo(target)
        }
    }

    fun showHeading(text: String, opening: Boolean = false) {
        val found = editor.outline().firstOrNull { it.second > 0 && it.third == text }
        if (found != null) toHeading(found.first, opening) else state.toastLater(tr("Die Überschrift „{text}“ gibt es in dieser Notiz nicht mehr.", "text" to text))
    }

    // Load the note (and reload it when it changes on another device).
    val body = remember(revision, noteId, unlockedRevision, state.vaultKey) { currentBody() }
    LaunchedEffect(body?.toString(), colors.dark) {
        val text = body?.toString() ?: return@LaunchedEffect
        if (locked && note.data.optString("title").isEmpty() && Model.blocksTitle(body).isNotEmpty()) {
            // Notes locked before titles stayed visible get theirs now.
            sync.update(noteId) { it.put("title", Model.blocksTitle(body)) }
        }
        if (text != loadedBlocks.value) {
            val firstLoad = loadedBlocks.value == null
            val before = loadedBlocks.value
            // Typed here a moment ago and not saved yet: combined with what came in, not overwritten by it (card bb77f3d7).
            if (!firstLoad && JSONArray(editor.toBlocks()).toString() != JSONArray(shown.value).toString()) save()
            else show(body)
            // Someone else's changes: since my last view when opening, right away while open.
            sync.get(noteId)?.let { current ->
                val changes = when {
                    firstLoad -> sync.changesSinceSeen(current, body)
                    before != null && sync.changedByOther(current) ->
                        Model.changedLines(Model.blockLines(JSONArray(before)), Model.blockLines(body)).ifEmpty { null }
                    else -> null
                }
                if (changes != null) {
                    editor.markChanged(changes)
                    activityNote = tr("{person} hat geändert · {shortDate} – die Änderungen sind markiert.", "person" to (sync.userName(current.updatedBy)), "shortDate" to (Model.shortDate(Model.modified(current))))
                }
                sync.rememberSeen(current, body)
            }
            // Opened by a bookmark on a heading; renamed or gone since: the note begins at its top.
            if (firstLoad && heading != null) showHeading(heading, opening = true)
            // A new, empty note starts with the keyboard open, like in Notes.
            if (firstLoad && body.length() <= 1 && body.optJSONObject(0)?.optString("x").isNullOrEmpty() && !trashed) {
                editor.post {
                    editor.requestFocus()
                    val input = context.getSystemService(android.content.Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
                    input.showSoftInput(editor, android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT)
                }
            }
        }
    }
    DisposableEffect(editor) {
        var job: kotlinx.coroutines.Job? = null
        editor.onEdited = {
            job?.cancel()
            job = scope.launch { delay(700); save() }
        }
        editor.onStyleChanged = {
            styleTick++
            if (linkQuery != null) {
                val query = editor.pendingLinkQuery()
                if (query == null) { editor.finishLink(null, null); linkQuery = null } else linkQuery = query
            }
        }
        // Links between notes (">>", like Apple's Notes).
        editor.noteTitle = { id -> sync.get(id)?.takeIf { !it.data.has("trashed") }?.let { Model.title(it) } }
        // @-mentions: the people the note is shared with (like Apple, only in shared notes).
        editor.userName = { id -> sync.userName(id).takeIf { it != "?" } }
        editor.mentionPeople = {
            sync.get(noteId)?.share?.let { share -> sync.shareMembers(share).filter { it != sync.userId }.map { it to sync.userName(it) } } ?: emptyList()
        }
        editor.onLinkRequested = { linkQuery = editor.pendingLinkQuery() ?: "" }
        // Attachments: decrypt under their own name and open with the app for the type.
        // A web address alone on a line → preview card, only if switched on (Settings → Link-Vorschau)
        // and never in locked notes. Only this phone fetches the page; picture and card are stored
        // encrypted in the note. Fails quietly: the address simply stays a link.
        editor.onLinkLine = { url ->
            val current = sync.get(noteId)
            if (sync.linkPreviews && current != null && !current.data.has("enc") && !trashed) sync.launch {
                try {
                    val found = LinkPreview.fetch(url)
                    val reference = found.picture?.let { sync.uploadFile(it, current.share) }
                    val block = LinkPreview.block(url, found, reference)
                    withContext(Dispatchers.Main) { if (editor.isAttachedToWindow) editor.replaceUrlLine(url, block) }
                } catch (error: Exception) {
                    logged("No link preview", error)
                }
            }
        }
        editor.onFootnotesChanged = { footnotes = it }
        editor.onFootnote = { footnoteMenu = it }
        // Recordings play in their message bubble (900036dc): play/pause, a tap on the waveform jumps there.
        editor.onAudio = { block, action, fraction ->
            val fileId = block.optString("f")
            if (player.playing == fileId) {
                if (action == "seek") {
                    player.seek((player.length * fraction).toLong())
                    if (player.paused) player.toggle()
                } else player.toggle()
            } else scope.launch {
                try {
                    val sound = withContext(Dispatchers.IO) { sync.fetchFile(fileId, sync.get(noteId)?.share) }
                    player.play(fileId, sound)
                    if (action == "seek") player.seek((player.length * fraction).toLong())
                } catch (error: Exception) {
                    state.showToast(errorText(error))
                }
            }
        }
        editor.loadWaveform = { fileId, done ->
            scope.launch {
                val peaks = withContext(Dispatchers.IO) {
                    runCatching {
                        val sound = sync.fetchFile(fileId, sync.get(noteId)?.share)
                        AudioNotes.length(sound)?.let { editor.showLength(fileId, it) }
                        AudioNotes.waveform(sound)
                    }
                        .onFailure { logged("No waveform", it) }.getOrNull()
                }
                done(peaks)
            }
        }
        // A tapped picture opens in the quick look (900036dc).
        editor.onOpenImage = { fileId ->
            scope.launch {
                try {
                    val look = withContext(Dispatchers.IO) {
                        val source = sync.fetchFile(fileId, sync.get(noteId)?.share)
                        val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                        android.graphics.BitmapFactory.decodeByteArray(source, 0, source.size, bounds)
                        val mime = bounds.outMimeType ?: "image/jpeg"
                        val name = tr("Bild.") + (android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: "jpg")
                        LookFile(sync.attachments.show(fileId.substringAfter(":"), name, source), mime)
                    }
                    state.quickLook = look
                } catch (error: Exception) {
                    state.showToast(errorText(error))
                }
            }
        }
        editor.onOpenFile = { block ->
            // Recordings play inside the note (like Apple), other files open in their app.
            if (block.optString("t") == "link") {
                linkMenu = block
            } else if (block.optString("t") == "table") {
                if (!trashed) tableEditing = block
            } else if (block.optString("t") == "math") {
                if (!trashed) mathEditing = block
            } else if (AudioNotes.isAudio(block)) {
                val fileId = block.getString("f")
                if (player.playing == fileId) player.stop()
                else scope.launch {
                    try {
                        val sound = withContext(Dispatchers.IO) { sync.fetchFile(fileId, sync.get(noteId)?.share) }
                        player.play(fileId, sound)
                    } catch (error: Exception) {
                        state.showToast(errorText(error))
                    }
                }
            } else scope.launch {
                try {
                    val file = withContext(Dispatchers.IO) {
                        val source = sync.fetchFile(block.getString("f"), sync.get(noteId)?.share)
                        sync.attachments.show(block.getString("f").substringAfter(":"), java.io.File(block.optString("n", tr("Datei"))).name, source)
                    }
                    state.quickLook = LookFile(file, block.optString("m", "application/octet-stream"))
                } catch (error: Exception) {
                    state.showToast(errorText(error))
                }
            }
        }
        editor.loadFilePreview = { block, done ->
            scope.launch {
                done(withContext(Dispatchers.IO) {
                    try {
                        val source = sync.fetchFile(block.getString("f"), sync.get(noteId)?.share)
                        sync.attachments.asFile(source) { file -> android.graphics.pdf.PdfRenderer(file).use { pdf ->
                            pdf.openPage(0).use { page ->
                                val scale = 160f / maxOf(page.width, page.height)
                                Bitmap.createBitmap((page.width * scale).toInt().coerceAtLeast(1), (page.height * scale).toInt().coerceAtLeast(1), Bitmap.Config.ARGB_8888).also {
                                    it.eraseColor(android.graphics.Color.WHITE)
                                    page.render(it, null, null, android.graphics.pdf.PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                }
                            }
                        } }
                    } catch (error: Exception) {
                        logged("No PDF preview", error)
                        null
                    }
                })
            }
        }
        editor.onOpenLink = state::openLink
        editor.onOpenNote = { id, place ->
            val target = sync.get(id)
            if (target == null || target.data.has("trashed")) state.toastLater(tr("Die verlinkte Notiz gibt es nicht mehr."))
            else if (id == noteId && place != null) showHeading(place)
            else { save(); state.push(Route.Editor(id, place)) }
        }
        onDispose {
            job?.cancel()
            save()
            // A new note left without anything in it is not kept (Apple: no stray "Neue Notiz").
            if (state.freshNotes.remove(noteId)) {
                val current = sync.get(noteId)
                if (current != null && !current.data.has("enc") && !current.data.has("trashed") && Model.isEmptyBody(Model.blocks(current))) {
                    sync.delete(noteId)
                }
            }
        }
    }
    editor.isEnabled = !trashed
    editor.autoSortChecked = sortChecked

    BackHandler { save(); state.pop() }

    Column(Modifier.fillMaxSize().background(colors.plain)) {
        NavBar(
            title = "", backLabel = backLabel(state, tr("Notizen")), onBack = { save(); state.pop() }, background = colors.plain,
            actions = {
                if (!trashed && !locked) BarButton(Glyph.Share, tr("Teilen")) { save(); state.push(Route.Share(note.id)) }
                // Like Apple: the open lock in an unlocked note locks it again right away.
                if (locked && state.vaultKey != null) BarButton(Glyph.LockOpen, tr("Jetzt sperren")) { state.lockAll() }
                BarButton(Glyph.More, tr("Mehr")) { save(); showMenu = true }
            },
        )
        if (trashed) {
            Row(Modifier.fillMaxWidth().background(colors.fill).padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(tr("Diese Notiz liegt in „Zuletzt gelöscht“."), style = Type.footnote, color = colors.label, modifier = Modifier.weight(1f))
                TextButton(tr("Wiederherstellen")) { restoreNote(state, note) }
            }
        }
        if (note.evicted) {
            Column(Modifier.fillMaxSize().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                GlyphIcon(if (loadFailed) Glyph.CloudOff else Glyph.Cloud, colors.secondary, 56.dp)
                Spacer(Modifier.height(16.dp))
                Text(if (loadFailed) tr("Die Notiz liegt nur auf dem Server") else tr("Wird vom Server geladen …"), style = Type.title3, color = colors.label)
                if (loadFailed) {
                    Spacer(Modifier.height(6.dp))
                    Text(tr("Sie kann geöffnet werden, sobald eine Verbindung besteht."), style = Type.subheadline, color = colors.secondary)
                }
            }
            return@Column
        }
        if (locked && body == null) {
            LockedPlaceholder(state) { unlockedRevision++ }
            return@Column
        }
        // Keep the cursor line visible above the keyboard: the editor is a platform EditText inside a
        // Compose scroll column, which does not follow the cursor by itself.
        fun keepCaretVisible() {
            val layout = editor.layout ?: return
            if (!editor.hasFocus() || viewportHeight <= 0) return
            val line = layout.getLineForOffset(editor.selectionEnd.coerceAtLeast(0))
            val margin = (32 * density.density).toInt()
            val top = (editorTop + editor.totalPaddingTop + layout.getLineTop(line)).toInt()
            val bottom = (editorTop + editor.totalPaddingTop + layout.getLineBottom(line)).toInt()
            val target = when {
                bottom + margin > scrollState.value + viewportHeight -> bottom + margin - viewportHeight
                top - margin < scrollState.value -> (top - margin).coerceAtLeast(0)
                else -> return
            }
            scope.launch { scrollState.animateScrollTo(target) }
        }
        DisposableEffect(editor) {
            editor.onCaretMoved = { keepCaretVisible() }
            onDispose { editor.onCaretMoved = null }
        }
        val imeBottom = WindowInsets.ime.getBottom(density)
        LaunchedEffect(imeBottom) { if (imeBottom > 0) { kotlinx.coroutines.delay(50); keepCaretVisible() } }
        // The format panel takes room below the text: keep the selection above it, without the
        // system's selection menu on top of the panel's buttons.
        // It stands in the keyboard's place, like in Notes on the iPhone (card 5ee312db): a tap in the text only moves the cursor.
        val input = remember { context.getSystemService(android.content.Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager }
        var typing by remember { mutableStateOf(false) }
        var cursorBefore by remember { mutableIntStateOf(0) }
        fun openFormat() {
            typing = imeBottom > 0; cursorBefore = editor.selectionEnd
            editor.showSoftInputOnFocus = false
            input.hideSoftInputFromWindow(editor.windowToken, 0)
            showFormat = true
        }
        /** Who was typing, or has tapped in the text meanwhile, goes on typing. */
        fun closeFormat() {
            showFormat = false; editor.showSoftInputOnFocus = true
            if (editor.hasFocus() && (typing || editor.selectionEnd != cursorBefore)) input.showSoftInput(editor, android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT)
        }
        LaunchedEffect(showFormat) {
            editor.selectionMenuSuppressed = showFormat
            editor.showSoftInputOnFocus = !showFormat
            if (showFormat) { kotlinx.coroutines.delay(80); keepCaretVisible() }
        }
        Column(Modifier.weight(1f).imePadding()) {
            Column(Modifier.weight(1f).onSizeChanged { viewportHeight = it.height }.verticalScroll(scrollState)) {
                Text(Model.longDate(Model.modified(note)), style = Type.footnote, color = colors.secondary,
                    modifier = Modifier.fillMaxWidth().padding(top = 4.dp, bottom = 6.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                activityNote?.let { message ->
                    Text(message, style = Type.footnote, color = colors.label,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 6.dp)
                            .background(colors.accent.copy(alpha = 0.16f), androidx.compose.foundation.shape.RoundedCornerShape(8.dp))
                            .padding(horizontal = 10.dp, vertical = 6.dp))
                }
                AndroidView({ editor }, Modifier.fillMaxWidth().onGloballyPositioned { editorTop = it.positionInParent().y })
                if (footnotes.isNotEmpty()) FootnoteList(footnotes)
                WaitingRows(state, noteId, "")
                val linkedFrom = remember(revision, noteId) { Model.linkedFrom(sync.all("note"), noteId) }
                if (linkedFrom.isNotEmpty()) LinkedFrom(linkedFrom) { save(); state.push(Route.Editor(it)) }
            }
            linkQuery?.let { query ->
                val mention = editor.linkKind == "mention"
                val choices = if (mention) editor.mentionPeople().filter { it.second.contains(query, ignoreCase = true) }
                    .map { (id, name) -> LinkChoice(id.toString(), name, "@$name") }
                else (if ('#' in query) emptyList() else Model.linkChoices(sync.all("note"), noteId, query).map { LinkChoice(it.id, Model.title(it), Model.title(it)) }) +
                    Model.headingChoices(sync.all("note"), query).map { LinkChoice(it.note.id, Model.title(it.note), it.heading, it.heading) }
                LinkPanel(if (mention) tr("Person erwähnen") else tr("Mit Notiz verlinken"), if (mention) Glyph.Person else Glyph.Notes,
                    if (mention) tr("Keine passende Person") else tr("Keine passende Notiz"), choices, onPick = { choice ->
                    linkQuery = null
                    editor.finishLink(choice.id, choice.title, choice.heading)
                }) { linkQuery = null; editor.finishLink(null, null) }
            }
            if (showFormat) FormatPanel(editor, styleTick, pro = sync.proFeatures, onFootnote = { showFormat = false; footnoteAt = editor.selectionStart.coerceAtLeast(0); footnoteNew = true },
                onMath = { showFormat = false; JSONObject().put("t", "math").put("x", "").let { block -> editor.insertMath(block); mathEditing = block } }) { closeFormat() }
            if (!trashed) EditorToolbar(
                onFormat = { if (showFormat) closeFormat() else openFormat() },
                onChecklist = { editor.applyParagraph("check") },
                // Like Apple: a 3×3 table, editing starts right away.
                onTable = { Model.newTable().let { block -> editor.insertTable(block); tableEditing = block } },
                onPhoto = {
                    if (locked) state.toastLater(tr("In gesperrten Notizen sind keine Fotos und Anhänge möglich."))
                    else photoMenu = true
                },
                // Like Apple: record audio into the note (encrypted like every attachment).
                onRecord = {
                    if (locked) state.toastLater(tr("In gesperrten Notizen sind keine Aufnahmen möglich."))
                    else state.requestMicrophone { granted -> if (granted) recording = true else state.toastLater(tr("Ohne Mikrofon-Erlaubnis keine Aufnahme.")) }
                },
                onCompose = { save(); state.pop(); newNote(state, note.data.optString("folder").let { "folder:$it" }) },
            )
        }
    }

    /** Like Apple: the open note as PDF, to the share sheet or the print dialog. */
    fun exportPdf(print: Boolean) {
        val blocks = editor.toBlocks()
        val title = blocks.firstOrNull { it.optString("x").isNotBlank() }?.optString("x")?.trim()?.take(120) ?: tr("Notiz")
        val header = "$title · ${Model.longDate(Model.modified(note))}"
        val share = note.share
        scope.launch {
            val file = withContext(Dispatchers.IO) {
                val folder = java.io.File(context.cacheDir, "reports").apply { mkdirs() }
                java.io.File(folder, NotePdf.fileName(title)).also { file ->
                    NotePdf.write(blocks, header, file) { reference ->
                        runCatching { RichEditor.decodeImage(sync.fetchFile(reference, share)) }.getOrNull()
                    }
                }
            }
            if (print) NotePdf.print(context, file, title) else state.shareFile(file, "application/pdf", title)
        }
    }

    if (showMenu) {
        ActionSheet(null, buildList {
            if (trashed) {
                add(SheetAction(tr("Wiederherstellen")) { restoreNote(state, note) })
                add(SheetAction(tr("Endgültig löschen"), destructive = true) { erasing = true })
            } else {
                add(SheetAction(if (note.data.optBoolean("pinned")) tr("Nicht mehr anheften") else tr("Anheften")) { state.change(note.id) { it.put("pinned", !it.optBoolean("pinned")) } })
                add(markAction(state, note))
                if (!locked && editor.outline().any { it.second > 0 }) add(SheetAction(tr("Überschrift merken …")) { marking = editor.outline().filter { it.second > 0 } })
                add(SheetAction(tr("Verschieben …")) { moving = true })
                if (sync.proFeatures && editor.outline().any { it.second > 0 }) add(SheetAction(tr("Gliederung …")) { outline = editor.outline() })
                add(SheetAction(tr("Alternative Titel …")) { aliasing = true })
                add(archiveAction(state, note))
                if (!locked) add(templateAction(state, note))
                if (!locked) add(SheetAction(tr("Teilen …")) { state.push(Route.Share(note.id)) })
                add(SheetAction(tr("Als PDF senden …")) { exportPdf(print = false) })
                add(SheetAction(tr("Drucken …")) { exportPdf(print = true) })
                add(SheetAction(if (locked) tr("Sperre entfernen") else tr("Notiz sperren")) { locking = !locked })
                if (!sync.isLocal) add(SheetAction(tr("Auf dem Gerät behalten: ") + Keep.label(sync.keepOf(note))) { keepChoice = true })
                add(SheetAction(if (sortChecked) tr("Abgehakte nicht mehr sortieren") else tr("Abgehakte nach unten sortieren")) { sortChecked = !sortChecked })
                add(SheetAction(tr("Löschen"), destructive = true) { trashNote(state, note); state.pop() })
            }
        }) { showMenu = false }
    }
    marking?.let { headings ->
        ActionSheet(tr("Überschrift merken"), headings.distinctBy { it.third }.map { (_, rank, title) ->
            val mark = Marks.heading(note.id, title)
            SheetAction("\u2003".repeat(rank - 1) + title + if (isMarked(sync, mark)) " ✓" else "") { toggleMark(state, mark) }
        }, leading = true) { marking = null }
    }
    // The headings of the note; one tapped is moved to the top of the screen.
    outline?.let { headings ->
        ActionSheet(tr("Gliederung"), headings.map { (place, rank, title) ->
            SheetAction("\u2003".repeat((rank - 1).coerceAtLeast(0)) + title) {
                toHeading(place)
            }
        }, leading = true) { outline = null }
    }
    if (aliasing) AlertDialog(tr("Alternative Titel"), tr("Weitere Namen für diese Notiz, durch Komma getrennt. Die Suche und „>>“ finden sie auch darunter.") +
        if (locked) " " + tr("Sie bleiben sichtbar wie der Titel, auch solange die Notiz gesperrt ist.") else "",
        tr("Sichern"), fields = listOf(AlertField(tr("z. B. Einkauf, Vorräte"), initial = Model.aliases(note).joinToString(", "))), onDismiss = { aliasing = false }) { values ->
        aliasing = false
        state.change(note.id) { Model.setAliases(it, values[0]) }
    }
    if (moving) MoveSheet(state, note) { moving = false }
    if (erasing) EraseQuestion(state, note, onDismiss = { erasing = false }) { state.pop() }
    if (keepChoice) {
        val current = note.data.optString("keep")
        ActionSheet(tr("Wie lange soll diese Notiz auf dem Handy bleiben?"),
            listOf(SheetAction(tr("Wie in den Einstellungen ({label})", "label" to (Keep.label(sync.keepDefault()))) + if (current.isEmpty()) " ✓" else "") {
                state.change(note.id) { it.remove("keep") }
            }) + Keep.choices.map { (value, label) ->
                SheetAction(label + if (value == current) " ✓" else "") { state.change(note.id) { it.put("keep", value) } }
            }) { keepChoice = false }
    }
    locking?.let { lock -> LockFlow(state, note, lock) { locking = null; unlockedRevision++ } }
    if (footnoteNew && body != null) AlertDialog(tr("Fußnote oder Quelle"), tr("An der Cursorstelle erscheint eine hochgestellte Nummer, der Text steht unter der Notiz und im PDF."),
        confirm = tr("Einfügen"), fields = listOf(AlertField(tr("z. B. Müller, Gartenbau, 2020, S. 41"), secret = locked)), onDismiss = { footnoteNew = false }) { values ->
        if (values[0].isNotBlank()) { editor.setSelection(footnoteAt.coerceAtMost(editor.text?.length ?: 0)); editor.insertFootnote(values[0]) }
        footnoteNew = false
    }
    footnoteMenu?.let { span ->
        ActionSheet(span.note.ifEmpty { tr("Fußnote") }, listOf(
            SheetAction(tr("Bearbeiten …")) { footnoteEdit = span },
            SheetAction(tr("Entfernen"), destructive = true) { editor.editFootnote(span, null) },
        )) { footnoteMenu = null }
    }
    footnoteEdit?.let { span ->
        AlertDialog(tr("Fußnote"), confirm = tr("Sichern"), fields = listOf(AlertField(tr("Text"), span.note, secret = locked)), onDismiss = { footnoteEdit = null }) { values ->
            if (values[0].isNotBlank()) editor.editFootnote(span, values[0])
            footnoteEdit = null
        }
    }
    linkMenu?.let { block ->
        ActionSheet(Links.address(block.optString("u")).take(200), listOf(
            SheetAction(tr("Im Browser öffnen")) {
                state.openLink(block.optString("u"))
            },
            SheetAction(tr("Nur als Adresse zeigen")) { editor.unlinkPreview(block) },
        )) { linkMenu = null }
    }
    if (photoMenu) {
        // Like Notes: take a photo or choose one.
        val place = AppState.Place(noteId, "", tr("Foto"))
        fun insert(bytes: ByteArray, mime: String, onKept: () -> Unit = {}) =
            state.attach(place, mime, bytes, state.blockFor(place, mime, bytes, photo = true), onKept) { id -> if (editor.isAttachedToWindow) { editor.insertImage(id); save() } }
        ActionSheet(null, listOf(
            SheetAction(tr("Foto aufnehmen")) { state.takePhoto(place) { bytes, mime, onKept -> insert(bytes, mime, onKept) } },
            SheetAction(tr("Aus Fotos wählen")) { state.pickImage { bytes, mime -> insert(bytes, mime) } },
            // Like Apple: attach a PDF or any other file (encrypted like photos).
            SheetAction(tr("Datei anhängen …")) {
                state.pickFile { name, mime, bytes ->
                    // Not of this screen: attaching goes on when the note is closed meanwhile.
                    sync.launch {
                        val length = if (mime.startsWith("audio/")) withContext(Dispatchers.IO) { AudioNotes.length(bytes) } else null
                        withContext(Dispatchers.Main) {
                            val file = AppState.Place(noteId, "", name)
                            val block = state.blockFor(file, mime, bytes, photo = false).apply { length?.let { put("d", it) } }
                            state.attach(file, mime, bytes, block) { id -> if (editor.isAttachedToWindow) { editor.insertFile(JSONObject(block.toString()).put("f", id)); save() } }
                        }
                    }
                }
            },
        )) { photoMenu = false }
    }
    mathEditing?.let { block ->
        val before = remember { block }
        MathEditor(block, onKeep = { now -> editor.replaceBlock(block, now); mathEditing = now; save() }, onDone = { changed ->
            editor.replaceBlock(block, changed)
            mathEditing = null
        }, onCancel = {
            // A new formula left empty is not kept; what was only kept on leaving the app goes back.
            if (before.optString("x").isBlank()) editor.replaceBlock(block, null) else if (block !== before) editor.replaceBlock(block, before)
            mathEditing = null
        })
    }
    tableEditing?.let { block ->
        TableEditor(block, onKeep = { now -> editor.replaceTable(block, now); tableEditing = now; save() }) { changed ->
            editor.replaceTable(block, changed)
            tableEditing = null
        }
    }
    if (recording) {
        RecordDialog(
            onDone = { file, length ->
                recording = false
                // Not of this screen: it may be on its way out, and the recording exists only once.
                sync.launch {
                    val bytes = try { file.readBytes() } catch (error: Exception) {
                        withContext(Dispatchers.Main) { state.showToast(errorText(error)) }
                        return@launch
                    }
                    withContext(Dispatchers.Main) {
                        val place = AppState.Place(noteId, "", file.name)
                        val block = state.blockFor(place, AudioNotes.mime, bytes, photo = false).put("d", Math.round(length * 10) / 10.0)
                        state.attach(place, AudioNotes.mime, bytes, block, onKept = { file.delete() }) { id ->
                            if (editor.isAttachedToWindow) { editor.insertFile(JSONObject(block.toString()).put("f", id)); save() }
                        }
                    }
                }
            },
            onFailed = { message -> recording = false; state.toastLater(message) },
            onCancel = { recording = false },
        )
    }
}

@Composable
private fun LockedPlaceholder(state: AppState, onUnlocked: () -> Unit) {
    val colors = palette
    var asking by remember { mutableStateOf(false) }
    fun unlock() {
        if (state.biometricEnabled) state.unlockWithBiometric { ok -> if (ok) onUnlocked() else asking = true }
        else asking = true
    }
    LaunchedEffect(Unit) { if (state.biometricEnabled) unlock() }
    Column(Modifier.fillMaxSize().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        GlyphIcon(Glyph.Lock, colors.secondary, 56.dp)
        Spacer(Modifier.height(16.dp))
        Text(tr("Diese Notiz ist gesperrt"), style = Type.title3, color = colors.label)
        Spacer(Modifier.height(6.dp))
        Text(if (state.biometricEnabled) tr("Entsperre sie mit Fingerabdruck, PIN oder Muster.") else tr("Gib dein Notizen-Passwort ein, um sie anzusehen."), style = Type.subheadline, color = colors.secondary)
        Spacer(Modifier.height(24.dp))
        PrimaryButton(tr("Notiz anzeigen"), modifier = Modifier.width(220.dp)) { unlock() }
    }
    if (asking) UnlockDialog(state, onDismiss = { asking = false }) { asking = false; onUnlocked() }
}

@Composable
fun UnlockDialog(state: AppState, reason: String = tr("Gib dein Notizen-Passwort ein."), onDismiss: () -> Unit, onUnlocked: () -> Unit) {
    val scope = rememberCoroutineScope()
    val hint = state.vaultObject()?.data?.optString("hint").orEmpty()
    // Like Apple: the hint only after a wrong password, then together with that message; the field starts empty again.
    var wrong by remember { mutableIntStateOf(0) }
    key(wrong) {
        AlertDialog(
            tr("Gesperrte Notizen"),
            if (wrong == 0) reason else tr("Falsches Passwort.") + if (hint.isNotEmpty()) tr("\nMerkhilfe: {hint}", "hint" to hint) else "",
            "OK", fields = listOf(AlertField(tr("Passwort"), password = true)), onDismiss = onDismiss,
        ) { values ->
            scope.launch {
                val ok = withContext(Dispatchers.Default) {
                    try { state.unlock(values[0]); true } catch (error: Exception) { false }
                }
                if (ok) onUnlocked() else wrong++
            }
        }
    }
}

/** What is wrong with a new notes password, typed twice; null: nothing (f70ba693). */
internal fun newPasswordProblem(new: String, again: String): String? = when {
    new.length < Vault.MIN_LENGTH -> tr("Das Passwort muss mindestens 6 Zeichen haben.")
    new != again -> tr("Die Passwörter stimmen nicht überein.")
    else -> null
}

/** Lock or unlock a note, creating the notes password first if needed. */
@Composable
fun LockFlow(state: AppState, note: SyncObject, lock: Boolean, onDone: () -> Unit) {
    val sync = state.sync
    val scope = rememberCoroutineScope()
    var problem by remember { mutableStateOf<String?>(null) }; var busy by remember { mutableStateOf(false) }

    fun perform() {
        val current = sync.get(note.id) ?: return onDone()
        if (current.evicted) {          // only its title is here: first the whole note, then once more (fcd46610)
            scope.launch {
                val failed = withContext(Dispatchers.IO) { try { sync.complete(current); null } catch (error: Exception) { error } }
                if (failed == null) perform() else { state.toastLater(errorText(failed)); onDone() }
            }
            return
        }
        if (lock == current.data.has("enc")) return onDone()          // already so, perhaps from another device
        val key = state.vaultKey ?: return onDone()
        val data = JSONObject(current.data.toString())
        if (lock) {
            val body = data.optJSONArray("body") ?: JSONArray()
            data.remove("body")
            data.put("enc", Vault.sealBody(key, body)).put("title", Model.blocksTitle(body)).put("modified", Model.now())
            sync.put("note", data, current.share, current.id)
            sync.changeMarks { Marks.locked(it, current.id) }
            state.toastLater(tr("Notiz gesperrt"))
            // Locking hides the content right away.
            state.lockAll()
        } else {
            val body = try { state.openLocked(data) } catch (error: Exception) {
                state.toastLater(tr("Diese Notiz lässt sich nicht öffnen. Es wurde nichts geändert."))
                return onDone()
            }
            data.remove("enc")
            data.remove("title")
            data.put("body", body)
            sync.put("note", data, current.share, current.id)
            state.toastLater(tr("Sperre entfernt"))
        }
        onDone()
    }

    when {
        lock && note.share != null -> {
            LaunchedEffect(Unit) { state.showToast(tr("Geteilte Notizen können nicht gesperrt werden.")); onDone() }
        }
        state.vaultKey != null -> LaunchedEffect(Unit) { state.touchVault(); perform() }
        !state.hasVault() -> AlertDialog(
            tr("Notizen-Passwort festlegen"),
            tr("Gesperrte Notizen werden auf dem Gerät mit diesem Passwort verschlüsselt – nicht einmal der Server kann sie lesen. Vergisst du es, lassen sich gesperrte Notizen nicht wiederherstellen."),
            tr("Festlegen"),
            fields = listOf(AlertField(tr("Passwort"), password = true), AlertField(tr("Bestätigen"), password = true), AlertField(tr("Merkhilfe"))),
            problem = problem, onDismiss = onDone,
        ) { values ->
            problem = newPasswordProblem(values[0], values[1])
            if (problem == null && !busy) {
                busy = true
                scope.launch {
                    withContext(Dispatchers.Default) { state.createVault(values[0], values[2]) }
                    perform()
                }
            }
        }
        else -> VaultUnlock(state, onDismiss = onDone) { perform() }
    }
}

/** Fingerprint / PIN / pattern if switched on, otherwise (or as fallback) the notes password. */
@Composable
fun VaultUnlock(state: AppState, onDismiss: () -> Unit, onUnlocked: () -> Unit) {
    var password by remember { mutableStateOf(!state.biometricEnabled) }
    if (!password) LaunchedEffect(Unit) { state.unlockWithBiometric { ok -> if (ok) onUnlocked() else password = true } }
    else UnlockDialog(state, onDismiss = onDismiss, onUnlocked = onUnlocked)
}

@Composable
private fun EditorToolbar(onFormat: () -> Unit, onChecklist: () -> Unit, onTable: () -> Unit, onPhoto: () -> Unit, onRecord: () -> Unit, onCompose: () -> Unit) {
    val colors = palette
    Column(Modifier.fillMaxWidth().background(colors.bar)) {
        HorizontalDivider(thickness = 0.5.dp, color = colors.separator)
        Row(Modifier.fillMaxWidth().navigationBarsPadding().height(48.dp).padding(horizontal = 8.dp),
            horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            BarButton(Glyph.Format, tr("Format"), onClick = onFormat)
            BarButton(Glyph.Checklist, tr("Checkliste"), onClick = onChecklist)
            BarButton(Glyph.Table, tr("Tabelle"), onClick = onTable)
            BarButton(Glyph.Photo, tr("Foto"), onClick = onPhoto)
            BarButton(Glyph.Mic, tr("Audio aufnehmen"), onClick = onRecord)
            BarButton(Glyph.Compose, tr("Neue Notiz"), onClick = onCompose)
        }
    }
}

/** [label]: what the row says; a heading has its note below. */
private class LinkChoice(val id: String, val title: String, val label: String, val heading: String? = null)

/** After ">>": notes and headings to link to, above the keyboard. Typing on filters the list. */
@Composable
private fun LinkPanel(heading: String, glyph: Glyph, empty: String, choices: List<LinkChoice>,
                      onPick: (LinkChoice) -> Unit, onClose: () -> Unit) {
    val colors = palette
    Column(Modifier.fillMaxWidth().background(colors.background)) {
        HorizontalDivider(thickness = 0.5.dp, color = colors.separator)
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 10.dp, top = 8.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(heading, style = Type.footnote, color = colors.secondary, modifier = Modifier.weight(1f))
            Box(Modifier.size(26.dp).clip(RoundedCornerShape(13.dp)).background(colors.fill).clickable(onClick = onClose), contentAlignment = Alignment.Center) {
                GlyphIcon(Glyph.Close, colors.secondary, 10.dp)
            }
        }
        Column(Modifier.fillMaxWidth().heightIn(max = 200.dp).verticalScroll(rememberScrollState())) {
            if (choices.isEmpty()) Text(empty, style = Type.subheadline, color = colors.tertiary,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
            choices.forEachIndexed { index, choice ->
                GroupRow(choice.label, glyph = if (choice.heading != null) Glyph.ListLines else glyph, subtitle = choice.title.takeIf { choice.heading != null }, chevron = false, divider = index < choices.lastIndex) { onPick(choice) }
            }
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun FormatPanel(editor: RichEditor, tick: Int, pro: Boolean, onFootnote: () -> Unit, onMath: () -> Unit = {}, onClose: () -> Unit) {
    val colors = palette
    val current = remember(tick) { editor.currentStyle() }
    val inline = remember(tick) { editor.activeInline() }
    Column(Modifier.fillMaxWidth().background(colors.background).padding(horizontal = 14.dp, vertical = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(tr("Format"), style = Type.headline, color = colors.label, modifier = Modifier.weight(1f))
            Box(Modifier.size(30.dp).clip(RoundedCornerShape(15.dp)).background(colors.fill).clickable(onClick = onClose), contentAlignment = Alignment.Center) {
                GlyphIcon(Glyph.Close, colors.secondary, 12.dp)
            }
        }
        Spacer(Modifier.height(8.dp))
        // With large type the rows get longer: the panel scrolls and leaves a third of the screen to the note.
        Column(Modifier.heightIn(max = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp * 2 / 3).dp).verticalScroll(rememberScrollState())) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((type, label, size, weight) in listOf(
                Quad("title", tr("Titel"), 20, FontWeight.Bold), Quad("heading", tr("Überschrift"), 17, FontWeight.Bold),
                Quad("subheading", tr("Unterüberschrift"), 15, FontWeight.SemiBold), Quad("body", tr("Text"), 15, FontWeight.Normal),
            )) {
                val active = current == type
                Text(label, fontSize = size.sp, fontWeight = weight, color = if (active) onColor(colors.accent) else colors.label, maxLines = 1,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(if (active) colors.accent else colors.surface)
                        .clickable { editor.applyParagraph(type) }.padding(horizontal = 8.dp, vertical = 8.dp))
            }
        }
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface)) {
                for ((name, label) in listOf("b" to "B", "i" to "I", "u" to "U", "s" to "S")) {
                    val active = name in inline
                    Text(label, fontSize = 18.sp,
                        fontWeight = if (name == "b") FontWeight.Bold else FontWeight.Normal,
                        fontStyle = if (name == "i") FontStyle.Italic else FontStyle.Normal,
                        textDecoration = when (name) { "u" -> TextDecoration.Underline; "s" -> TextDecoration.LineThrough; else -> null },
                        color = if (active) onColor(colors.accent) else colors.label,
                        modifier = Modifier.background(if (active) colors.accent else Color.Transparent)
                            .clickable { editor.toggleInline(name) }.padding(horizontal = 14.dp, vertical = 8.dp))
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        // Highlight colors like in Apple's Notes; the active color is ringed, tapping it again removes it.
        FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(tr("Markieren"), fontSize = 15.sp, color = colors.label, modifier = Modifier.padding(end = 4.dp).align(Alignment.CenterVertically))
            for ((name, rgb) in HIGHLIGHTS) {
                val active = name in inline
                Box(Modifier.size(30.dp).clip(RoundedCornerShape(15.dp))
                    .background(if (active) colors.label else Color.Transparent).padding(if (active) 2.dp else 0.dp)
                    .clip(RoundedCornerShape(15.dp)).background(Color(0xFF000000 or rgb.toLong()))
                    .clickable { editor.setHighlight(name) })
            }
            Box(Modifier.size(30.dp).clip(RoundedCornerShape(15.dp)).background(colors.surface).clickable { editor.setHighlight(null) },
                contentAlignment = Alignment.Center) {
                GlyphIcon(Glyph.Close, colors.secondary, 10.dp)
            }
        }
        Spacer(Modifier.height(8.dp))
        // Text color (like Apple: purple, pink, orange, mint, blue).
        FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(tr("Textfarbe"), fontSize = 15.sp, color = colors.label, modifier = Modifier.padding(end = 4.dp).align(Alignment.CenterVertically))
            for ((name, rgb) in TEXT_COLORS) {
                val active = name in inline
                Box(Modifier.size(30.dp).clip(RoundedCornerShape(15.dp)).background(if (active) colors.fill else colors.surface)
                    .clickable { editor.setTextColorStyle(name) }, contentAlignment = Alignment.Center) {
                    Text("A", fontSize = 17.sp, fontWeight = FontWeight.Bold, color = Color(0xFF000000 or rgb.toLong()))
                }
            }
            Box(Modifier.size(30.dp).clip(RoundedCornerShape(15.dp)).background(colors.surface).clickable { editor.setTextColorStyle(null) },
                contentAlignment = Alignment.Center) {
                GlyphIcon(Glyph.Close, colors.secondary, 10.dp)
            }
        }
        Spacer(Modifier.height(8.dp))
        // Font and paragraph alignment.
        val align = remember(tick) { editor.currentAlignment() }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((name, label, family) in listOf(Triple(null, tr("Standard"), FontFamily.Default), Triple("f:serif", tr("Serif"), FontFamily.Serif),
                Triple("f:mono", tr("Mono"), FontFamily.Monospace))) {
                val active = if (name == null) FONTS.keys.none { it in inline } else name in inline
                Text(label, fontSize = 14.sp, fontFamily = family, color = if (active) onColor(colors.accent) else colors.label,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(if (active) colors.accent else colors.surface)
                        .clickable { editor.setFont(name) }.padding(horizontal = 7.dp, vertical = 8.dp))
            }
            for ((name, label) in listOf(null to tr("Links"), "center" to tr("Mitte"), "right" to tr("Rechts"))) {
                val active = align == name
                Text(label, fontSize = 14.sp, color = if (active) onColor(colors.accent) else colors.label,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(if (active) colors.accent else colors.surface)
                        .clickable { editor.setAlignment(name) }.padding(horizontal = 7.dp, vertical = 8.dp))
            }
        }
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((type, label) in listOf("bullet" to tr("• Liste"), "dash" to tr("– Liste"), "number" to tr("1. Liste"), "mono" to tr("Mono"), "quote" to tr("Zitat"))) {
                val active = current == type
                Text(label, fontSize = 14.sp, color = if (active) onColor(colors.accent) else colors.label,
                    fontFamily = if (type == "mono") FontFamily.Monospace else FontFamily.Default,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(if (active) colors.accent else colors.surface)
                        .clickable { editor.applyParagraph(type) }.padding(horizontal = 9.dp, vertical = 8.dp))
            }
        }
        Spacer(Modifier.height(8.dp))
        // Note boxes (b51e91a0): once more takes the box away.
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((type, label) in listOf("info" to tr("Info"), "tip" to tr("Tipp"), "warn" to tr("Warnung"), "ask" to tr("Frage"))) {
                val active = current == type
                Row(Modifier.clip(RoundedCornerShape(8.dp)).background(if (active) colors.accent else colors.surface)
                    .clickable { editor.applyParagraph(type) }.padding(horizontal = 9.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    androidx.compose.foundation.Canvas(Modifier.size(14.dp)) {
                        drawContext.canvas.nativeCanvas.let { Hints.draw(it, type, size.width / 2, size.height / 2, size.width / 2, colors.dark) }
                    }
                    Text(label, fontSize = 14.sp, color = if (active) onColor(colors.accent) else colors.label, modifier = Modifier.padding(start = 6.dp))
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(tr("Ausrücken"), fontSize = 14.sp, color = colors.label,
                modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable { editor.indent(-1) }.padding(horizontal = 10.dp, vertical = 8.dp))
            Text(tr("Einrücken"), fontSize = 14.sp, color = colors.label,
                modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable { editor.indent(1) }.padding(horizontal = 10.dp, vertical = 8.dp))
            // Also: "---" and Enter on an empty line.
            Text(tr("Trennlinie"), fontSize = 14.sp, color = colors.label,
                modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable { editor.insertDivider() }.padding(horizontal = 10.dp, vertical = 8.dp))
        }
        // Profi-Funktionen only when switched on (Settings) – Tante Erna sees a calm panel.
        if (pro) {
            Spacer(Modifier.height(8.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(tr("Code"), fontSize = 15.sp, color = colors.label, fontFamily = FontFamily.Monospace, modifier = Modifier.padding(end = 4.dp).align(Alignment.CenterVertically))
                for ((lang, label) in io.github.veritasx1.linotes.data.Syntax.LANGUAGES) {
                    Text(label, fontSize = 14.sp, color = colors.label, fontFamily = FontFamily.Monospace,
                        modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable { editor.makeCode(lang) }
                            .padding(horizontal = 9.dp, vertical = 8.dp))
                }
            }
            Spacer(Modifier.height(8.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(tr("Fußnote / Quelle …"), fontSize = 14.sp, color = colors.label,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable(onClick = onFootnote)
                        .padding(horizontal = 10.dp, vertical = 8.dp))
                Text(tr("Formel (LaTeX) …"), fontSize = 14.sp, color = colors.label, fontFamily = FontFamily.Serif,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(colors.surface).clickable(onClick = onMath)
                        .padding(horizontal = 10.dp, vertical = 8.dp))
            }
        }
        }
    }
}

private data class Quad(val type: String, val label: String, val size: Int, val weight: FontWeight)

/** Under the note: "Verlinkt von", the notes that link here (a4cbb82d). */
@Composable
private fun LinkedFrom(notes: List<io.github.veritasx1.linotes.data.SyncObject>, onOpen: (String) -> Unit) {
    val colors = palette
    Column(Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 24.dp)) {
        HorizontalDivider(Modifier.padding(horizontal = 20.dp).width(120.dp), 0.8.dp, colors.separator)
        Text(tr("Verlinkt von"), style = Type.subheadline.copy(fontWeight = FontWeight.SemiBold), color = colors.label,
            modifier = Modifier.padding(horizontal = 20.dp).padding(top = 8.dp))
        notes.forEach { note ->
            Row(Modifier.fillMaxWidth().clickable(onClickLabel = tr("Öffnen")) { onOpen(note.id) }.heightIn(min = 44.dp).padding(horizontal = 20.dp),
                verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                GlyphIcon(Glyph.Notes, colors.accentText, 18.dp)
                Spacer(Modifier.width(10.dp))
                Text(Model.title(note), style = Type.body, color = colors.accentText, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            }
        }
    }
}

/** Under the note: "Fußnoten und Quellen", numbered like in the text. */
@Composable
private fun FootnoteList(notes: List<String>) {
    val colors = palette
    Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(top = 12.dp, bottom = 24.dp)) {
        HorizontalDivider(Modifier.width(120.dp), 0.8.dp, colors.separator)
        Text(tr("Fußnoten und Quellen"), style = Type.subheadline.copy(fontWeight = FontWeight.SemiBold), color = colors.label,
            modifier = Modifier.padding(top = 8.dp, bottom = 4.dp))
        notes.forEachIndexed { index, note ->
            Row(Modifier.padding(vertical = 2.dp)) {
                Text("${index + 1}", style = Type.footnote.copy(fontWeight = FontWeight.Bold), color = colors.accentText, modifier = Modifier.width(20.dp))
                Text(note, style = Type.footnote, color = colors.label)
            }
        }
    }
}

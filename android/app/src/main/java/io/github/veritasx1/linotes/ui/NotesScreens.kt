package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.i18n.trn
import io.github.veritasx1.linotes.logged

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

// ================================================================
// FOLDERS (the start screen of Notes)
// ================================================================

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FoldersScreen(state: AppState, revision: Long) {
    val colors = palette
    val sync = state.sync
    var query by rememberSaveable { mutableStateOf("") }
    var newFolder by rememberSaveable { mutableStateOf(false) }
    var folderMenu by rememberObject(sync)
    var rename by rememberObject(sync)
    var newSubfolder by rememberObject(sync)
    var movingFolder by rememberObject(sync)
    var keyfileHint by remember { mutableStateOf(sync.keyfileHintDue()) }
    var keyfile by remember { mutableStateOf(false) }
    var newHere by rememberObjectAnd(sync)

    var markMenu by remember { mutableStateOf<JSONObject?>(null) }
    val marks = remember(revision) { marksSeen(sync) }
    val notes = remember(revision) { sync.all("note") }
    val kept = notes.filter { !it.data.has("trashed") }
    val live = kept.filter { !Model.archived(it) }
    val archivedNotes = kept.filter { Model.archived(it) }
    val folders = remember(revision) { sync.all("folder").sortedWith(compareBy({ it.data.optDouble("order", 0.0) }, { it.data.optString("name").lowercase() })) }
    val tags = remember(revision) { Model.tagTree(live.flatMap { Model.tags(it) }.toSet()) }
    fun count(predicate: (SyncObject) -> Boolean) = live.count(predicate)

    LargeTitleScreen(
        title = tr("Ordner"),
        actions = {
            // Like Apple's "Lock Now": shown while locked notes are open.
            if (state.vaultKey != null) BarButton(Glyph.LockOpen, tr("Entsperrte Notizen jetzt sperren")) { state.lockAll() }
            BarButton(Glyph.Gear, tr("Einstellungen")) { state.push(Route.Settings) }
            BarButton(Glyph.FolderPlus, tr("Neuer Ordner")) { newFolder = true }
            BarButton(Glyph.Compose, tr("Neue Notiz")) { newNote(state, null) }
        },
    ) {
        item(key = "search") {
            SearchField(query, { query = it }, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        }
        if (keyfileHint) item(key = "keyfile-hint") {
            // A friendly reminder after a few days of use – not at the first start (Tante Erna).
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp).clip(RoundedCornerShape(12.dp)).background(colors.surface).padding(16.dp)) {
                Text(tr("Sichere deinen Account"), style = Type.headline, color = colors.label)
                Text(tr("Mit einer Schlüsseldatei kommst du an deine Notizen, auch wenn dein Handy einmal verloren geht."),
                    style = Type.subheadline, color = colors.secondary, modifier = Modifier.padding(top = 4.dp, bottom = 8.dp))
                Row {
                    TextButton(tr("Jetzt sichern"), bold = true) { keyfile = true }
                    TextButton(tr("Später"), color = colors.secondary) { sync.snoozeKeyfileHint(); keyfileHint = false }
                }
            }
        }
        if (query.isNotBlank()) {
            // The search also finds what is in the archive (marked "im Archiv").
            val hits = kept.filter { Model.noteMatches(it, query) }
            item(key = "mark-search") { MarkSearch(state, query, "all", revision) }
            section("hits", header = trn("{n} Treffer", "{n} Treffer", hits.size)) {
                hits.sortedByDescending { Model.modified(it) }.forEachIndexed { index, note ->
                    NoteRow(state, note, index < hits.lastIndex) { state.push(Route.Editor(note.id)) }
                }
            }
            return@LargeTitleScreen
        }
        marksSection(state, marks) { markMenu = it }
        // Drag a folder onto the heading to take it to the top level.
        section("mine", header = tr("Meine Notizen"), headerDrop = Pair({ it.startsWith("folder:") }, { dropOnFolder(state, it, null) })) {
            GroupRow(tr("Heute"), Glyph.Calendar, detail = io.github.veritasx1.linotes.data.Dates.withWeekday(java.time.LocalDate.now())) { openToday(state) }
            GroupRow(tr("Alle Notizen"), Glyph.Notes, detail = "${live.size}") { state.push(Route.NoteList("all")) }
            folderTree(sync, folders.filter { it.share == null }).forEach { (folder, depth) ->
                GroupRow(folder.data.optString("name", trn("Ordner", "Ordner", 1)), Glyph.Folder, detail = "${count { it.data.optString("folder") == folder.id }}",
                    indent = (20 * depth).dp, dragPayload = "folder:${folder.id}",
                    modifier = Modifier.dropZone({ acceptsOnFolder(it, folder.id) }) { dropOnFolder(state, it, folder.id) },
                    onLongClick = { folderMenu = folder }) { state.push(Route.NoteList("folder:${folder.id}")) }
            }
            GroupRow(tr("Gesperrt"), Glyph.Lock, detail = "${count { Model.isLocked(it) }}") { state.push(Route.NoteList("locked")) }
            if (archivedNotes.isNotEmpty()) GroupRow(tr("Archiv"), Glyph.Archive, detail = "${archivedNotes.size}") { state.push(Route.NoteList("archive")) }
            GroupRow(tr("Zuletzt gelöscht"), Glyph.Trash, detail = "${notes.count { it.data.has("trashed") }}", divider = false) {
                state.push(Route.NoteList("trash"))
            }
        }
        val shared = folders.filter { it.share != null }
        val loose = live.filter { it.share != null && sync.get(it.data.optString("folder")) == null }
        if (shared.isNotEmpty() || loose.isNotEmpty()) section("shared", header = tr("Geteilt"), footer = tr("Geteilte Ordner und Notizen – Ende-zu-Ende verschlüsselt.")) {
            if (loose.isNotEmpty()) GroupRow(tr("Mit mir geteilt"), Glyph.Person, detail = "${loose.size}", divider = shared.isNotEmpty()) {
                state.push(Route.NoteList("shared-notes"))
            }
            val sharedTree = folderTree(sync, shared)
            sharedTree.forEachIndexed { index, (folder, depth) ->
                GroupRow(folder.data.optString("name", trn("Ordner", "Ordner", 1)), if (depth == 0) Glyph.FolderShared else Glyph.Folder,
                    detail = "${count { it.data.optString("folder") == folder.id }}", indent = (20 * depth).dp,
                    dragPayload = "folder:${folder.id}",
                    modifier = Modifier.dropZone({ acceptsOnFolder(it, folder.id) }) { dropOnFolder(state, it, folder.id) },
                    divider = index < sharedTree.lastIndex, onLongClick = { folderMenu = folder }) {
                    state.push(Route.NoteList("folder:${folder.id}"))
                }
            }
        }
        if (tags.isNotEmpty()) {
            item(key = "tags") {
                Column(Modifier.padding(horizontal = 16.dp).padding(top = 18.dp)) {
                    Text(tr("Tags"), style = Type.title3.copy(fontWeight = FontWeight.Bold), color = colors.label, modifier = Modifier.padding(start = 4.dp, bottom = 8.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        tags.filter { it.second.isEmpty() }.forEach { (tag, _) -> TagChip("#$tag", tag, state) }
                    }
                    // tags with levels: one row each, what is below it follows its parent
                    tags.filter { it.second.isNotEmpty() }.forEach { (top, below) ->
                        FlowRow(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            TagChip("#$top", top, state)
                            Box(Modifier.align(Alignment.CenterVertically)) { GlyphIcon(Glyph.Chevron, colors.tertiary, 12.dp) }
                            below.forEach { TagChip(it.substringAfter("/"), it, state) }
                        }
                    }
                }
            }
        }
    }

    markMenu?.let { mark -> MarkMenu(state, mark) { markMenu = null } }
    if (newFolder) {
        FolderDialog(onDismiss = { newFolder = false }) { name, isShared ->
            sync.put("folder", JSONObject().put("name", name).put("order", Model.now()))
            newFolder = false
        }
    }
    newSubfolder?.let { parent -> CreateInFolder(state, parent, "folder") { newSubfolder = null } }
    movingFolder?.let { folder -> MoveToFolderSheet(state, folder) { movingFolder = null } }
    if (keyfile) KeyfileDialog(state) { keyfile = false; keyfileHint = sync.keyfileHintDue() }
    newHere?.let { (folder, kind) -> CreateInFolder(state, folder, kind) { newHere = null } }
    folderMenu?.let { folder ->
        val protected = folder.id == Model.privateFolder(sync.userId)
        ActionSheet(folder.data.optString("name"), buildList {
            add(SheetAction(tr("Umbenennen")) { rename = folder })
            add(SheetAction(tr("Teilen …")) { state.push(Route.Share(folder.id)) })
            add(SheetAction(tr("Neuer Unterordner …")) { newSubfolder = folder })
            add(SheetAction(tr("Neue Liste hier …")) { newHere = folder to "list" })
            add(SheetAction(tr("Neues Board hier …")) { newHere = folder to "board" })
            add(SheetAction(tr("Verschieben nach …")) { movingFolder = folder })
            val forDays = (sync.dayFolder?.takeIf { sync.get(it) != null } ?: Model.privateFolder(sync.userId)) == folder.id
            add(SheetAction(tr("Tagesnotizen hier ablegen") + if (forDays) " ✓" else "") { sync.dayFolder = folder.id.takeIf { !protected } })
            if (!protected) add(SheetAction(tr("Ordner löschen …"), destructive = true) { state.askDelete(folder) })
        }) { folderMenu = null }
    }
    rename?.let { folder ->
        AlertDialog(tr("Ordner umbenennen"), confirm = tr("Sichern"), fields = listOf(AlertField(tr("Name"), folder.data.optString("name"))),
            onDismiss = { rename = null }) { values ->
            if (values[0].isNotBlank()) sync.update(folder.id) { it.put("name", values[0].trim()) }
            rename = null
        }
    }
}

@Composable
fun FolderDialog(onDismiss: () -> Unit, onCreate: (String, Boolean) -> Unit) {
    AlertDialog(tr("Neuer Ordner"), tr("Neue Ordner sind privat. Über „Teilen“ kannst du sie freigeben."), tr("Sichern"),
        fields = listOf(AlertField(tr("Name"))), onDismiss = onDismiss) { values ->
        if (values[0].isNotBlank()) onCreate(values[0].trim(), false) else onDismiss()
    }
}

fun newNote(state: AppState, folderKey: String?) {
    val sync = state.sync
    val folder = folderKey?.removePrefix("folder:")?.let { sync.get(it) } ?: sync.get(Model.privateFolder(sync.userId))
    val now = Model.now()
    val body = org.json.JSONArray().put(JSONObject().put("t", "title").put("x", ""))
    val note = sync.put("note", JSONObject().put("folder", folder?.id).put("body", body).put("created", now).put("modified", now),
        folder?.share)
    state.freshNotes.add(note.id)
    state.push(Route.Editor(note.id))
}

/** The note for today: opens it, or makes it in the folder chosen for it (34ea608b). */
fun openToday(state: AppState, today: java.time.LocalDate = java.time.LocalDate.now()) {
    val sync = state.sync
    val folder = sync.dayFolder?.let { sync.get(it) } ?: sync.get(Model.privateFolder(sync.userId))
    val note = Model.dayNote(sync.all("note"), today, sync.userId) ?: run {
        val diary = Model.BUILTIN_TEMPLATES.first { it.first == "tagebuch" }.third
        val now = Model.now()
        sync.put("note", JSONObject().put("folder", folder?.id).put("day", today.toString()).put("created", now).put("modified", now)
            .put("body", org.json.JSONArray(Model.fillTemplate(diary, today.atTime(java.time.LocalTime.now())))), folder?.share,
            // the one of that id was deleted or lies in the trash: a new one of its own
            Model.dayId(today, sync.userId).takeUnless { sync.exists(it) })
    }
    state.push(Route.Editor(note.id))
}

/** A new note from a template, with {{Datum}}, {{Uhrzeit}}, {{Wochentag}} filled in. Pictures and files of a
 *  template from another place are re-encrypted for the new note's folder (in the background). */
fun newNoteFromTemplate(state: AppState, folderKey: String?, blocks: List<JSONObject>, source: SyncObject?) {
    val sync = state.sync
    val folder = folderKey?.removePrefix("folder:")?.let { sync.get(it) } ?: sync.get(Model.privateFolder(sync.userId))
    sync.launch {
        // Of an own template perhaps only the title is here (fcd46610).
        val from = if (source?.evicted == true) try {
            Model.blocks(sync.complete(source)).let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
        } catch (error: Exception) { state.toastLater(errorText(error)); return@launch } else blocks
        val body = org.json.JSONArray(Model.fillTemplate(from, java.time.LocalDateTime.now()))
        val data = JSONObject().put("body", body)
        val content = if (source != null && source.share != folder?.share)
            sync.rekeyFiles(SyncObject(source.id, "note", source.share, source.owner, data, false, 0, 0.0, 0), folder?.share) else data
        val now = Model.now()
        val note = sync.put("note", JSONObject().put("folder", folder?.id).put("body", content.getJSONArray("body"))
            .put("created", now).put("modified", now), folder?.share)
        kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { state.push(Route.Editor(note.id)) }
    }
}

/** "Neue Notiz aus Vorlage": own templates first, then the shipped ones. */
@Composable
fun TemplateSheet(state: AppState, folderKey: String?, onDone: () -> Unit) {
    val sync = state.sync
    val own = sync.all("note").filter { it.data.optBoolean("template") && !it.data.has("trashed") && !Model.isLocked(it) }
        .sortedBy { Model.title(it).lowercase() }
    ActionSheet(tr("Neue Notiz aus Vorlage"), own.map { note ->
        SheetAction(Model.title(note).ifEmpty { tr("Vorlage") }) { newNoteFromTemplate(state, folderKey, Model.blocks(note).let { a -> (0 until a.length()).map { a.getJSONObject(it) } }, note) }
    } + Model.BUILTIN_TEMPLATES.map { (_, name, blocks) ->
        SheetAction(name) { newNoteFromTemplate(state, folderKey, blocks, null) }
    }, onDismiss = onDone)
}

fun templateAction(state: AppState, note: SyncObject): SheetAction {
    val template = note.data.optBoolean("template")
    return SheetAction(if (template) tr("Nicht mehr als Vorlage") else tr("Als Vorlage verwenden")) {
        state.change(note.id, if (template) tr("Keine Vorlage mehr") else tr("Als Vorlage gemerkt – „…“ → „Neue Notiz aus Vorlage“")) {
            if (template) it.remove("template") else it.put("template", true)
        }
    }
}

// ================================================================
// NOTE LIST
// ================================================================

@Composable
private fun TagChip(label: String, tag: String, state: AppState) {
    Text(label, style = Type.subheadline, color = palette.label,
        modifier = Modifier.clip(RoundedCornerShape(16.dp)).background(palette.surface)
            .clickable(onClickLabel = "#$tag") { state.push(Route.NoteList("tag:$tag")) }.padding(horizontal = 12.dp, vertical = 6.dp))
}

fun notesFor(sync: SyncEngine, key: String): Pair<List<SyncObject>, String> {
    val notes = sync.all("note")
    if (key == "trash") return notes.filter { it.data.has("trashed") } to tr("Zuletzt gelöscht")
    val kept = notes.filter { !it.data.has("trashed") }
    if (key == "archive") return kept.filter { Model.archived(it) } to tr("Archiv")
    val live = kept.filter { !Model.archived(it) }
    return when {
        key == "locked" -> live.filter { Model.isLocked(it) } to tr("Gesperrt")
        key == "shared-notes" -> live.filter { it.share != null && sync.get(it.data.optString("folder")) == null } to tr("Mit mir geteilt")
        key.startsWith("folder:") -> {
            val id = key.removePrefix("folder:")
            live.filter { it.data.optString("folder") == id } to (sync.get(id)?.data?.optString("name") ?: trn("Ordner", "Ordner", 1))
        }
        key.startsWith("tag:") -> {
            val tag = key.removePrefix("tag:")
            live.filter { note -> Model.tags(note).any { Model.tagWithin(it, tag) } } to "#$tag"
        }
        else -> live to tr("Alle Notizen")
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NoteListScreen(state: AppState, key: String, revision: Long, search: String = "") {
    val sync = state.sync
    val (notes, title) = remember(revision, key) { notesFor(sync, key) }
    val folderId = key.removePrefix("folder:").takeIf { key.startsWith("folder:") }
    val folderLists = remember(revision, key) { if (folderId == null) emptyList() else sync.all("list").filter { it.data.optString("folder") == folderId && !Model.archived(it) }.sortedBy { it.data.optString("name").lowercase() } }
    val folderBoards = remember(revision, key) { if (folderId == null) emptyList() else sync.all("board").filter { it.data.optString("folder") == folderId && !Model.archived(it) }.sortedBy { it.data.optString("name").lowercase() } }
    val subfolders = remember(revision, key) {
        if (!key.startsWith("folder:")) emptyList()
        else sync.all("folder").filter { folderParent(sync, it) == key.removePrefix("folder:") }
            .sortedWith(compareBy({ it.data.optDouble("order", 0.0) }, { it.data.optString("name").lowercase() }))
    }
    var query by rememberSaveable(key, search) { mutableStateOf(search) }
    var menu by rememberObject(sync)
    var createMenu by remember { mutableStateOf(false) }
    var creating by remember { mutableStateOf<String?>(null) }
    var moving by rememberObject(sync)
    var erasing by rememberObject(sync)
    var swiped by remember { mutableStateOf<String?>(null) }
    var locking by remember { mutableStateOf<Pair<SyncObject, Boolean>?>(null) }

    // Searching "Alle Notizen" also finds archived notes (marked "im Archiv").
    val pool = if (key == "all" && query.isNotBlank()) notes + notesFor(sync, "archive").first else notes
    val shown = pool.filter { query.isBlank() || Model.noteMatches(it, query) }
    var sortMenu by remember { mutableStateOf(false) }
    var templates by remember { mutableStateOf(false) }
    var gallery by remember { mutableStateOf(sync.noteGallery) }
    val sorted = Model.sortNotes(shown, sync.noteSort(), pinnedFirst = key != "trash")
    val groups = sorted.groupBy { it.group }

    LargeTitleScreen(
        title = title,
        backLabel = backLabel(state, tr("Ordner")),
        onBack = { state.pop() },
        subtitle = trn("{n} Notiz", "{n} Notizen", notes.size),
        actions = {
            if (state.vaultKey != null) BarButton(Glyph.LockOpen, tr("Entsperrte Notizen jetzt sperren")) { state.lockAll() }
            // Inside a folder: create a subfolder, list or board here – the folder as a project's filing place.
            if (folderId != null) BarButton(Glyph.FolderPlus, tr("Neu in diesem Ordner")) { createMenu = true }
            BarButton(Glyph.More, tr("Ansicht und Sortierung")) { sortMenu = true }
            if (key != "trash") BarButton(Glyph.Compose, tr("Neue Notiz")) { newNote(state, key.takeIf { it.startsWith("folder:") }) }
        },
    ) {
        item(key = "search") { SearchField(query, { query = it }, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) }
        if (query.isNotBlank() && key != "trash") item(key = "mark-search") { MarkSearch(state, query, key, revision) }
        if (subfolders.isNotEmpty() && query.isBlank()) section("subfolders", header = tr("Ordner")) {
            subfolders.forEachIndexed { index, folder ->
                GroupRow(folder.data.optString("name", trn("Ordner", "Ordner", 1)), Glyph.Folder,
                    detail = "${sync.all("note").count { it.data.optString("folder") == folder.id && !it.data.has("trashed") }}",
                    dragPayload = "folder:${folder.id}",
                    modifier = Modifier.dropZone({ acceptsOnFolder(it, folder.id) }) { dropOnFolder(state, it, folder.id) },
                    divider = index < subfolders.lastIndex) { state.push(Route.NoteList("folder:${folder.id}")) }
            }
        }
        if (folderLists.isNotEmpty() && query.isBlank()) section("folder-lists", header = tr("Listen")) {
            folderLists.forEachIndexed { index, list ->
                GroupRow(list.data.optString("name", tr("Liste")), Glyph.Cart, tint = listColor(list),
                    detail = "${sync.all("item").count { it.data.optString("list") == list.id && !it.data.optBoolean("done") }}",
                    dragPayload = "list:${list.id}", divider = index < folderLists.lastIndex) { state.push(Route.ListDetail(list.id)) }
            }
        }
        if (folderBoards.isNotEmpty() && query.isBlank()) section("folder-boards", header = tr("Boards")) {
            folderBoards.forEachIndexed { index, board ->
                GroupRow(board.data.optString("name", tr("Board")), Glyph.Board,
                    detail = "${sync.all("card").count { it.data.optString("board") == board.id && !it.data.optBoolean("archived") }}",
                    dragPayload = "board:${board.id}", divider = index < folderBoards.lastIndex) { state.push(Route.Board(board.id)) }
            }
        }
        val folderHasMore = subfolders.isNotEmpty() || folderLists.isNotEmpty() || folderBoards.isNotEmpty()
        if (shown.isEmpty() && (!folderHasMore || query.isNotBlank())) item(key = "empty") { EmptyState(if (query.isBlank()) tr("Keine Notizen") else tr("Keine Treffer")) }
        if (gallery) groups.forEach { (group, items) ->
            item(key = "gallery-$group") {
                GalleryGroup(state, group.ifEmpty { null }, items) { menu = it }
            }
        } else groups.forEach { (group, items) ->
            section("group-$group", header = group.ifEmpty { null }) {
                items.forEachIndexed { index, item ->
                    SwipeNoteRow(state, item.note, index < items.lastIndex, swiped, { swiped = it }, stamp = item.stamp,
                        onMove = { moving = item.note }, onErase = { erasing = item.note }, onMenu = { menu = item.note })
                }
            }
        }
    }

    menu?.let { note ->
        val trashed = note.data.has("trashed")
        val locked = Model.isLocked(note)
        ActionSheet(Model.title(note), if (trashed) listOf(
            SheetAction(tr("Wiederherstellen")) { restoreNote(state, note) },
            SheetAction(tr("Endgültig löschen"), destructive = true) { erasing = note },
        ) else listOf(
            SheetAction(if (note.data.optBoolean("pinned")) tr("Nicht mehr anheften") else tr("Anheften")) { state.change(note.id) { it.put("pinned", !it.optBoolean("pinned")) } },
            markAction(state, note),
            SheetAction(tr("Verschieben …")) { moving = note },
            archiveAction(state, note),
            templateAction(state, note),
            SheetAction(tr("Teilen …")) { if (locked) state.toastLater(tr("Gesperrte Notizen können nicht geteilt werden.")) else state.push(Route.Share(note.id)) },
            SheetAction(if (locked) tr("Sperre entfernen") else tr("Notiz sperren")) { locking = note to !locked },
            SheetAction(tr("Löschen"), destructive = true) { trashNote(state, note) },
        )) { menu = null }
    }
    moving?.let { note -> MoveSheet(state, note) { moving = null } }
    erasing?.let { note -> EraseQuestion(state, note, onDismiss = { erasing = null }) }
    // Like Apple: "View as Gallery / List" and the sort order in one menu.
    if (templates) TemplateSheet(state, key.takeIf { it.startsWith("folder:") }) { templates = false }
    if (sortMenu) ActionSheet(null, listOf(
        SheetAction(tr("Neue Notiz aus Vorlage …")) { templates = true },
        SheetAction(if (gallery) tr("Als Liste anzeigen") else tr("Als Galerie anzeigen")) { gallery = !gallery; sync.noteGallery = gallery },
    ) + Model.NOTE_SORTS.map { (order, label) ->
        SheetAction(tr("Sortieren nach {label}", "label" to label) + if (order == sync.noteSort()) " ✓" else "") { sync.setNoteSort(order) }
    }) { sortMenu = false }
    if (createMenu) ActionSheet(tr("Neu in diesem Ordner"), listOf(
        SheetAction(tr("Neuer Unterordner")) { creating = "folder" },
        SheetAction(tr("Neue Liste")) { creating = "list" },
        SheetAction(tr("Neues Board")) { creating = "board" },
    )) { createMenu = false }
    creating?.let { kind -> sync.get(folderId ?: "")?.let { folder -> CreateInFolder(state, folder, kind) { creating = null } } }
    locking?.let { (note, lock) -> LockFlow(state, note, lock) { locking = null } }
}

fun trashNote(state: AppState, note: SyncObject) {
    state.change(note.id, tr("In „Zuletzt gelöscht“ verschoben")) { it.put("trashed", Model.now()) }
}

fun restoreNote(state: AppState, note: SyncObject) {
    val sync = state.sync
    sync.launch {
        state.toastLater(try {
            val home = sync.restoreNote(note.id)
            if (home == null) tr("Notiz wiederhergestellt")
            else tr("Notiz wiederhergestellt. Ihren Ordner gibt es nicht mehr, sie liegt jetzt in „{name}“.", "name" to home)
        } catch (error: Exception) { errorText(error) })
    }
}

/** A note in its list: to the left the buttons, to the right it is pinned (card 3950bd32, like Apple). */
@Composable
fun SwipeNoteRow(state: AppState, note: SyncObject, divider: Boolean, swiped: String?, onSwiped: (String?) -> Unit, stamp: Double? = null,
                 onMove: () -> Unit, onErase: () -> Unit, onMenu: () -> Unit) {
    val colors = palette
    val trashed = note.data.has("trashed")
    val pinned = note.data.optBoolean("pinned")
    val pin = SwipeAction(if (pinned) tr("Nicht mehr anheften") else tr("Anheften"), Glyph.Pin, colors.accent) { state.change(note.id) { it.put("pinned", !it.optBoolean("pinned")) } }
    val delete = SwipeAction(tr("Löschen"), Glyph.Trash, SWIPE_RED) { if (trashed) onErase() else trashNote(state, note) }
    SwipeRow(note.id, swiped, onSwiped, leading = pin.takeIf { !trashed },
        trailing = if (trashed) listOf(delete) else listOf(SwipeAction(tr("Verschieben"), Glyph.Folder, SWIPE_INDIGO, onMove), delete)) {
        Box(Modifier.background(colors.surface)) {
            NoteRow(state, note, divider, stamp = stamp, onLongClick = onMenu) { state.push(Route.Editor(note.id)) }
        }
    }
}

/** Asked before a note is gone for good, wherever that is chosen – the same words as on Ubuntu. */
@Composable
fun EraseQuestion(state: AppState, note: SyncObject, onDismiss: () -> Unit, onErased: () -> Unit = {}) {
    AlertDialog(tr("Endgültig löschen?"), tr("Die Notiz wird auf allen Geräten gelöscht."), tr("Löschen"), destructive = true, onDismiss = onDismiss) {
        onDismiss()
        state.sync.delete(note.id)
        onErased()
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun NoteRow(state: AppState, note: SyncObject, divider: Boolean, stamp: Double? = null, onLongClick: (() -> Unit)? = null, onClick: () -> Unit) {
    val colors = palette
    val sync = state.sync
    val image = Model.image(note)
    // Hold and move to drag the note onto a folder; hold and release for the menu.
    Column(Modifier.fillMaxWidth().background(colors.surface).combinedClickable(onClick = onClick).holdToDrag("note:${note.id}", onLongClick)) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (sync.unread(note)) {
                        // Changed by someone else since I looked (like Apple's blue dot).
                        Box(Modifier.size(8.dp).background(colors.accent, androidx.compose.foundation.shape.CircleShape))
                        Spacer(Modifier.width(6.dp))
                    }
                    if (Model.isLocked(note)) {
                        GlyphIcon(Glyph.Lock, colors.secondary, 15.dp)
                        Spacer(Modifier.width(4.dp))
                    }
                    Text(Model.title(note), style = Type.headline, color = colors.label, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false))
                    if (note.share != null) {
                        Spacer(Modifier.width(6.dp))
                        GlyphIcon(Glyph.Person, colors.secondary, 14.dp)
                    }
                }
                Row {
                    // Found by a search although archived: say so.
                    Text((if (note.data.optBoolean("template")) tr("Vorlage · ") else "") + (if (Model.archived(note)) tr("im Archiv · ") else "") +
                        Model.shortDate(stamp ?: Model.modified(note)),
                        style = Type.subheadline, color = colors.label)
                    Spacer(Modifier.width(8.dp))
                    Text(Model.preview(note).ifEmpty { if (Model.isLocked(note)) trn("Gesperrt", "Gesperrt", 1) else tr("Kein weiterer Text") },
                        style = Type.subheadline, color = colors.secondary, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                if (note.share != null && note.updatedBy != 0 && note.updatedBy != sync.userId) {
                    Text(tr("Zuletzt bearbeitet von {person}", "person" to (sync.userName(note.updatedBy))), style = Type.footnote, color = colors.secondary)
                }
            }
            if (image != null) {
                Spacer(Modifier.width(10.dp))
                Thumbnail(sync, image, note.share, 48)
            }
        }
        if (divider) HorizontalDivider(Modifier.padding(start = 16.dp), 0.5.dp, colors.separator)
    }
}

/** One date group of the gallery: two cards per row (photo or the start of the text, title, date). */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun GalleryGroup(state: AppState, header: String?, items: List<Model.Sorted>, onMenu: (SyncObject) -> Unit) {
    val colors = palette
    Column(Modifier.padding(horizontal = 16.dp).padding(top = if (header != null) 18.dp else 10.dp)) {
        if (header != null) Text(header, style = Type.title3.copy(fontWeight = FontWeight.Bold), color = colors.label,
            modifier = Modifier.padding(start = 4.dp, bottom = 8.dp))
        for (row in items.chunked(2)) {
            Row(Modifier.fillMaxWidth().padding(bottom = 14.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                for (item in row) {
                    val note = item.note
                    Column(Modifier.weight(1f).combinedClickable(onLongClick = { onMenu(note) }) { state.push(Route.Editor(note.id)) },
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        val image = Model.image(note)
                        Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(10.dp)).background(colors.surface)
                            .border(0.5.dp, colors.separator, RoundedCornerShape(10.dp))) {
                            when {
                                image != null -> Thumbnail(state.sync, image, note.share, 0, Modifier.fillMaxSize())
                                Model.isLocked(note) -> GlyphIcon(Glyph.Lock, colors.secondary, 28.dp, Modifier.align(Alignment.Center))
                                else -> Text(Model.preview(note).take(160), style = Type.footnote, color = colors.secondary,
                                    overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(10.dp))
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(Model.title(note), style = Type.subheadline.copy(fontWeight = FontWeight.SemiBold), color = colors.label,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(Model.shortDate(item.stamp), style = Type.footnote, color = colors.secondary)
                    }
                }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

@Composable
fun Thumbnail(sync: SyncEngine, fileId: String, share: String?, size: Int, modifier: Modifier = Modifier.size(size.dp)) {
    val bitmap by produceState<ImageBitmap?>(null, fileId) {
        value = withContext(Dispatchers.IO) {
            try {
                val bytes = sync.fetchFile(fileId, share)
                RichEditor.decodeImage(bytes, maxSize = 480)?.asImageBitmap()
                    .also { if (it == null) logged("Thumbnail not readable, ${bytes.size} bytes") }
            } catch (error: Exception) {
                logged("Thumbnail not loaded", error)
                null
            }
        }
    }
    Box(modifier.clip(RoundedCornerShape(6.dp)).background(palette.fill)) {
        bitmap?.let { Image(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
    }
}

/** Names where "back" really leads, the page under this one (card 448bd832) – the same while this page slides out. */
@Composable
fun backLabel(state: AppState, otherwise: String): String = remember {
    val sync = state.sync
    fun name(id: String) = sync.get(id)?.data?.optString("name")
    when (val under = state.stack.getOrNull(state.stack.lastIndex - 1)) {
        Route.Folders -> tr("Ordner")
        is Route.NoteList -> notesFor(sync, under.key).second
        is Route.Editor -> sync.get(under.noteId)?.let { Model.title(it) }
        Route.Lists -> tr("Listen")
        Route.Boards -> tr("Aufgaben")
        Route.Plans -> tr("Pläne")
        is Route.ListDetail -> name(under.listId)
        is Route.Board -> name(under.boardId)
        is Route.Plan -> name(under.planId)
        else -> null
    }?.takeIf { it.isNotBlank() } ?: otherwise
}

/** A folder to choose: its path, and whether others see it. */
fun folderLabel(sync: SyncEngine, folder: SyncObject): String =
    folderPath(sync, folder).let { if (folder.share != null) tr("{name} (geteilt)", "name" to it) else it }

@Composable
fun MoveSheet(state: AppState, note: SyncObject, onDone: () -> Unit) {
    val sync = state.sync
    val folders = sync.all("folder").filter { it.id != note.data.optString("folder") }
        .sortedWith(compareBy({ it.share != null }, { folderPath(sync, it).lowercase() }))
    // Someone else's shared note cannot go into a private folder (moveNoteTo): no folder that would stay empty.
    val mayLeave = note.share == null || note.owner == sync.userId
    var creating by rememberSaveable { mutableStateOf(false) }
    if (creating) FolderDialog(onDismiss = onDone) { name, _ ->
        val folder = sync.put("folder", JSONObject().put("name", name).put("order", Model.now()))
        onDone()
        moveNoteTo(state, note.id, folder.id)
    }
    else ActionSheet(tr("Verschieben nach"), (if (mayLeave) listOf(SheetAction(tr("Neuer Ordner") + " …") { creating = true }) else emptyList()) +
        folders.map { folder ->
            val label = folderLabel(sync, folder)
            SheetAction(label) { onDone(); moveNoteTo(state, note.id, folder.id) }
        }, dismissAfter = true, onDismiss = onDone)
}

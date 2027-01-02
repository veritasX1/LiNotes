package io.github.veritasx1.linotes.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.i18n.trn
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Card bdbca841: whatever takes something away for good goes through here. Lists, boards, cards and plans have no
 *  „Zuletzt gelöscht“, and deleting reaches everyone they are shared with – so it is asked first, by name and number.
 *  One entry of a list goes at once and can be taken back for a few seconds. */

/** What goes along with [obj]; the question counts exactly what [deleteWithContents] deletes. */
fun contentsOf(sync: SyncEngine, obj: SyncObject): List<SyncObject> = when (obj.kind) {
    "board" -> (sync.all("card") + sync.all("column")).filter { it.data.optString("board") == obj.id }
    "column" -> sync.all("card").filter { it.data.optString("column") == obj.id }
    "list" -> sync.all("item").filter { it.data.optString("list") == obj.id }
    "folder" -> (folderDescendants(sync, obj.id) - obj.id).mapNotNull { sync.get(it) }
    else -> emptyList()
}

/** Notes that go to „Zuletzt gelöscht“ with their folder. */
private fun doomedNotes(sync: SyncEngine, obj: SyncObject): List<SyncObject> {
    if (obj.kind != "folder") return emptyList()
    val doomed = folderDescendants(sync, obj.id) + obj.id
    return sync.all("note").filter { it.data.optString("folder") in doomed && !it.data.has("trashed") }
}

/** Blocking if of some of the notes only the title is here: they are all fetched before anything changes (fcd46610). */
fun deleteWithContents(sync: SyncEngine, obj: SyncObject) {
    if (obj.kind == "folder") {
        val notes = doomedNotes(sync, obj)
        notes.forEach { sync.complete(it) }
        // All its notes go to „Zuletzt gelöscht“. Lists, boards and plans have no trash: they stay, just without a folder.
        val doomed = folderDescendants(sync, obj.id) + obj.id
        for (note in notes) sync.change(note.id) { it.put("trashed", Model.now()) }
        for (item in sync.all("list") + sync.all("board") + sync.all("plan")) if (item.data.optString("folder") in doomed) sync.update(item.id) { it.remove("folder") }
    }
    contentsOf(sync, obj).forEach { sync.delete(it.id) }
    sync.delete(obj.id)
}

/** The name in the question; a card has a title, and everything can be without one. Long ones are cut inside the quotes. */
private fun nameOf(obj: SyncObject) = shortName(obj.data.optString(if (obj.kind == "card") "title" else "name").trim().ifEmpty {
    when (obj.kind) { "board" -> tr("Board"); "column" -> tr("Spalte"); "list" -> tr("Liste"); "plan" -> tr("Plan"); "folder" -> trn("Ordner", "Ordner", 1); else -> tr("Karte") }
})

fun shortName(name: String, most: Int = 60) = if (name.length <= most) name else name.take(most - 1).trimEnd() + "…"

fun deleteTitle(sync: SyncEngine, obj: SyncObject): String {
    val name = "name" to nameOf(obj); val shared = obj.share != null
    return when (obj.kind) {
        "board" -> if (shared) tr("Geteiltes Board „{name}“ löschen?", name) else tr("Board „{name}“ löschen?", name)
        "column" -> tr("Spalte „{name}“ löschen?", name)
        "list" -> if (shared) tr("Geteilte Liste „{name}“ löschen?", name) else tr("Liste „{name}“ löschen?", name)
        "plan" -> if (shared) tr("Geteilten Plan „{name}“ löschen?", name) else tr("Plan „{name}“ löschen?", name)
        "folder" -> if (contentsOf(sync, obj).isEmpty()) (if (shared) tr("Geteilten Ordner „{name}“ löschen?", name) else tr("Ordner „{name}“ löschen?", name))
            else if (shared) tr("Geteilten Ordner „{name}“ und seine Unterordner löschen?", name) else tr("Ordner „{name}“ und seine Unterordner löschen?", name)
        else -> tr("Karte „{name}“ löschen?", name)
    }
}

/** What is gone then, in one sentence of its own for each case – sentences put together read wrong in other languages (card 220208cf). */
fun deleteMessage(sync: SyncEngine, obj: SyncObject): String {
    val shared = obj.share != null
    val n = contentsOf(sync, obj).count { it.kind == "card" || it.kind == "item" }
    return when (obj.kind) {
        "board" -> when {
            n == 0 -> if (shared) tr("Das Board wird endgültig gelöscht, auch bei allen, mit denen es geteilt ist.") else tr("Das Board wird endgültig gelöscht.")
            shared -> trn("Das Board und seine Karte werden endgültig gelöscht, auch bei allen, mit denen es geteilt ist.", "Das Board und seine {n} Karten werden endgültig gelöscht, auch bei allen, mit denen es geteilt ist.", n)
            else -> trn("Das Board und seine Karte werden endgültig gelöscht.", "Das Board und seine {n} Karten werden endgültig gelöscht.", n)
        }
        "column" -> when {
            n == 0 -> if (shared) tr("Die Spalte wird endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.") else tr("Die Spalte wird endgültig gelöscht.")
            shared -> trn("Die Spalte und ihre Karte werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", "Die Spalte und ihre {n} Karten werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", n)
            else -> trn("Die Spalte und ihre Karte werden endgültig gelöscht.", "Die Spalte und ihre {n} Karten werden endgültig gelöscht.", n)
        }
        "list" -> when {
            n == 0 -> if (shared) tr("Die Liste wird endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.") else tr("Die Liste wird endgültig gelöscht.")
            shared -> trn("Die Liste und ihr Eintrag werden endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.", "Die Liste und ihre {n} Einträge werden endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.", n)
            else -> trn("Die Liste und ihr Eintrag werden endgültig gelöscht.", "Die Liste und ihre {n} Einträge werden endgültig gelöscht.", n)
        }
        "plan" -> if (shared) tr("Der Plan wird endgültig gelöscht, auch bei allen, mit denen er geteilt ist.") else tr("Der Plan wird endgültig gelöscht.")
        "folder" -> folderMessage(sync, obj, shared)
        else -> {
            val proof = obj.data.optJSONArray("evidence")?.length() ?: 0
            when {
                proof == 0 -> if (shared) tr("Die Karte wird endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.") else tr("Die Karte wird endgültig gelöscht.")
                shared -> trn("Die Karte und ihr Nachweis werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", "Die Karte und ihre {n} Nachweise werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", proof)
                else -> trn("Die Karte und ihr Nachweis werden endgültig gelöscht.", "Die Karte und ihre {n} Nachweise werden endgültig gelöscht.", proof)
            }
        }
    }
}

internal fun folderMessage(sync: SyncEngine, folder: SyncObject, shared: Boolean): String {
    val inside = folderDescendants(sync, folder.id) + folder.id
    fun count(kind: String) = sync.all(kind).count { it.data.optString("folder") in inside && !it.data.has("trashed") }
    val notes = count("note")
    val only = listOf("list", "board", "plan").all { count(it) == 0 }
    return when {
        shared && notes == 0 && !only -> tr("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Listen, Boards und Pläne bleiben ohne Ordner erhalten.")
        shared && notes == 0 -> tr("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist.")
        shared -> trn("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
            "Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. {n} Notizen daraus liegen danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.", notes)
        notes == 0 && inside.size == 1 && only -> tr("Der Ordner ist leer.")
        notes == 0 -> tr("Darin sind keine Notizen. Listen, Boards und Pläne bleiben ohne Ordner erhalten.")
        else -> trn("Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
            "{n} Notizen daraus liegen danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.", notes)
    }
}

/** A question waiting for its answer; the words are made anew with every change, a card may come in meanwhile. */
class Deletion(val title: () -> String, val message: () -> String, val confirm: String = tr("Löschen"), val destructive: Boolean = true, val act: () -> Unit)

/** Before someone loses what was shared with them: nothing is deleted, only asked (b12a85f8). */
fun AppState.askFirst(title: String, message: String, confirm: String, act: () -> Unit) {
    deletion = Deletion({ shortName(title) }, { message }, confirm, destructive = false, act = act)
}

fun AppState.askDelete(obj: SyncObject, then: () -> Unit = {}) {
    deletion = Deletion({ deleteTitle(sync, sync.get(obj.id) ?: obj) }, { deleteMessage(sync, sync.get(obj.id) ?: obj) }) {
        val now = sync.get(obj.id)
        if (now == null || doomedNotes(sync, now).none { it.evicted }) { now?.let { deleteWithContents(sync, it) }; then() }
        else sync.launch {
            try { deleteWithContents(sync, now); withContext(Dispatchers.Main) { then() } } catch (error: Exception) { toastLater(errorText(error)) }
        }
    }
}

fun AppState.askClearDone(list: SyncObject) {
    fun done() = contentsOf(sync, list).filter { it.data.optBoolean("done") }
    if (done().isEmpty()) return
    deletion = Deletion({ tr("Erledigte in „{name}“ löschen?", "name" to nameOf(list)) }, {
        val n = done().size
        if (list.share != null) trn("{n} Eintrag wird endgültig gelöscht, auch bei allen, mit denen die Liste geteilt ist.", "{n} Einträge werden endgültig gelöscht, auch bei allen, mit denen die Liste geteilt ist.", n)
        else trn("{n} Eintrag wird endgültig gelöscht.", "{n} Einträge werden endgültig gelöscht.", n)
    }) { done().forEach { sync.delete(it.id) } }
}

/** One entry of a list: gone at once, with a way back. It comes back as a new entry – the old one may be deleted on the server already. */
fun AppState.deleteItem(item: SyncObject) {
    val kept = sync.get(item.id) ?: return
    sync.delete(kept.id)
    undo = Undo(tr("„{name}“ gelöscht", "name" to shortName(kept.data.optString("text"), 40))) { sync.put("item", kept.data, kept.share) }
}

class Undo(val text: String, val act: () -> Unit)

/** Above every screen, next to the toast. */
@Composable
fun DeletionQuestion(state: AppState) {
    val question = state.deletion ?: return
    // Read here: nothing else would draw the question anew when something comes in meanwhile.
    val revision by state.sync.revision.collectAsState()
    val (title, message) = remember(question, revision) { question.title() to question.message() }
    AlertDialog(title, message, question.confirm, destructive = question.destructive, onDismiss = { state.deletion = null }) {
        state.deletion = null
        question.act()
    }
}

/** „„Milch“ gelöscht   Rückgängig“ for some seconds. */
@Composable
fun UndoBar(state: AppState) {
    val undo = state.undo ?: return
    val dark = palette.dark
    LaunchedEffect(undo) { kotlinx.coroutines.delay(UNDO_MILLIS); if (state.undo === undo) state.undo = null }
    Box(Modifier.fillMaxSize().imePadding().navigationBarsPadding().padding(start = 16.dp, end = 16.dp, bottom = 70.dp), contentAlignment = Alignment.BottomCenter) {
        Row(Modifier.clip(RoundedCornerShape(22.dp)).background(if (dark) Color.White else Color(0xE6222222)).heightIn(min = 44.dp).padding(start = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            val ink = if (dark) Color.Black else Color.White
            Text(undo.text, style = Type.subheadline, color = ink, maxLines = 2, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f, fill = false).semantics { liveRegion = LiveRegionMode.Polite })
            Box(Modifier.heightIn(min = 44.dp).clickable(role = Role.Button) { state.undo = null; undo.act() }.padding(horizontal = 16.dp), contentAlignment = Alignment.Center) {
                Text(tr("Rückgängig"), style = Type.subheadline.copy(fontWeight = FontWeight.SemiBold), color = ink)
            }
        }
    }
}

const val UNDO_MILLIS = 10_000L

/** For a part of something that stays: a row, a column, a task, an attachment. */
@Composable
fun RemoveQuestion(name: String, message: String, onDismiss: () -> Unit, onRemove: () -> Unit) =
    AlertDialog(tr("„{name}“ löschen?", "name" to shortName(name)), message, tr("Löschen"), destructive = true, onDismiss = onDismiss) { onRemove() }

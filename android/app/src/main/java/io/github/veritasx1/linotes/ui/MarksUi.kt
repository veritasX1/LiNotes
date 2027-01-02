package io.github.veritasx1.linotes.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.data.Marks
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.i18n.tr
import org.json.JSONObject

/** The bookmarks that can be used now, in their order. */
fun marksSeen(sync: SyncEngine): List<JSONObject> = sync.marks().filter { mark -> Marks.usable(mark) { sync.get(it)?.data } }

fun isMarked(sync: SyncEngine, mark: JSONObject) = sync.marks().any { Marks.same(it, mark) }

fun toggleMark(state: AppState, mark: JSONObject) {
    val had = isMarked(state.sync, mark)
    state.sync.changeMarks { Marks.toggle(it, mark) }
    state.toastLater(if (had) tr("Lesezeichen entfernt") else tr("Lesezeichen gesetzt – du findest es in der Ordnerübersicht."))
}

/** For the menu of a note. */
fun markAction(state: AppState, note: SyncObject): SheetAction {
    val mark = Marks.note(note.id)
    return SheetAction(if (isMarked(state.sync, mark)) tr("Lesezeichen entfernen") else tr("Lesezeichen setzen")) { toggleMark(state, mark) }
}

private fun noteTitle(sync: SyncEngine, id: String) = sync.get(id)?.let { Model.title(it) }?.ifEmpty { null } ?: tr("Neue Notiz")

fun openMark(state: AppState, mark: JSONObject) = when (mark.optString("k")) {
    "search" -> {
        // The folder searched in is gone: search everywhere.
        val view = mark.optString("in"); val folder = view.removePrefix("folder:")
        state.push(Route.NoteList(if (view.isEmpty() || view.startsWith("folder:") && state.sync.get(folder) == null) "all" else view, mark.optString("q")))
    }
    "heading" -> state.push(Route.Editor(mark.optString("n"), mark.optString("x")))
    else -> state.push(Route.Editor(mark.optString("n")))
}

/** "Lesezeichen" in the overview of the folders; without any there is no such section. */
fun LazyListScope.marksSection(state: AppState, marks: List<JSONObject>, onMenu: (JSONObject) -> Unit) {
    val sync = state.sync
    if (marks.isNotEmpty()) section("marks", header = tr("Lesezeichen")) {
        marks.forEachIndexed { index, mark ->
            val id = mark.optString("n")
            val (title, below) = when (mark.optString("k")) {
                "search" -> mark.optString("q") to notesFor(sync, mark.optString("in")).second
                "heading" -> mark.optString("x") to noteTitle(sync, id)
                else -> noteTitle(sync, id) to null
            }
            GroupRow(title, if (mark.optString("k") == "search") Glyph.Search else Glyph.Bookmark, subtitle = below, divider = index < marks.lastIndex,
                onLongClick = { onMenu(mark) }) { openMark(state, mark) }
        }
    }
}

/** Below the search field while something is typed: keep this search, or take it away again. */
@Composable
fun MarkSearch(state: AppState, query: String, view: String, revision: Long) {
    val mark = Marks.search(query, view)
    val marked = remember(revision, query, view) { isMarked(state.sync, mark) }
    Box(Modifier.padding(horizontal = 8.dp)) {
        TextButton(if (marked) tr("Lesezeichen für diese Suche entfernen") else tr("Suche als Lesezeichen merken")) { toggleMark(state, mark) }
    }
}

@Composable
fun MarkMenu(state: AppState, mark: JSONObject, onDone: () -> Unit) {
    val sync = state.sync
    val seen = marksSeen(sync); val place = seen.indexOfFirst { Marks.same(it, mark) }
    fun move(by: Int) = sync.changeMarks { marks -> Marks.move(marks, mark, by) { other -> Marks.usable(other) { sync.get(it)?.data } } }
    ActionSheet(tr("Lesezeichen"), buildList {
        if (place > 0) add(SheetAction(tr("Nach oben")) { move(-1) })
        if (place in 0 until seen.lastIndex) add(SheetAction(tr("Nach unten")) { move(1) })
        add(SheetAction(tr("Lesezeichen entfernen"), destructive = true) { toggleMark(state, mark) })
    }, onDismiss = onDone)
}

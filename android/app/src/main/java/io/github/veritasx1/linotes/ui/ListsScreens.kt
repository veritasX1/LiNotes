package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncObject
import org.json.JSONObject

// The first entry is the default for lists without a color: the app's accent yellow.
val LIST_COLORS = listOf(
    "gelb" to Color(0xFFE6A200), "orange" to Color(0xFFFF9500), "rot" to Color(0xFFFF3B30),
    "grün" to Color(0xFF34C759), "blau" to Color(0xFF007AFF), "lila" to Color(0xFFAF52DE),
)

fun listColor(obj: SyncObject): Color = LIST_COLORS.firstOrNull { it.first == obj.data.optString("color") }?.second ?: LIST_COLORS[0].second

@Composable
fun ListsScreen(state: AppState, revision: Long) {
    val sync = state.sync
    val everything = remember(revision) { sync.all("list").sortedWith(compareBy({ it.data.optDouble("order", 0.0) }, { it.data.optString("name") })) }
    val lists = everything.filter { !Model.archived(it) }
    val archivedLists = everything.filter { Model.archived(it) }
    var archiveOpen by remember { mutableStateOf(false) }
    val items = remember(revision) { sync.all("item") }
    var creating by rememberSaveable { mutableStateOf(false) }
    var menu by rememberObject(sync)
    var renaming by rememberObject(sync)
    var moving by rememberObject(sync)

    LargeTitleScreen(
        title = tr("Listen"),
        actions = { BarButton(Glyph.Plus, tr("Neue Liste")) { creating = true } },
    ) {
        if (lists.isEmpty()) item { EmptyState(tr("Keine Listen"), glyph = Glyph.Cart) }
        // Grouped by folder: unfiled lists first ("Meine Listen"), then one section per folder.
        // Drag a list onto a section heading to move it into that folder (or out, on "Meine Listen").
        for ((folder, group) in groupByFolder(sync, lists)) section("lists-${folder?.id}", header = folder?.let { folderPath(sync, it) } ?: tr("Meine Listen"),
            headerDrop = Pair({ it.startsWith("list:") }, { dropOnFolder(state, it, folder?.id) })) {
            group.forEachIndexed { index, list ->
                val open = items.count { it.data.optString("list") == list.id && !it.data.optBoolean("done") }
                GroupRow(
                    title = list.data.optString("name", tr("Liste")),
                    subtitle = shareLabel(sync, list),
                    detail = "$open",
                    divider = index < group.lastIndex,
                    onLongClick = { menu = list },
                    dragPayload = "list:${list.id}",
                    glyph = Glyph.Cart,
                    tint = listColor(list),
                ) { state.push(Route.ListDetail(list.id)) }
            }
        }
        archiveSection("lists", archivedLists, archiveOpen, { archiveOpen = !archiveOpen }) { list, divider ->
            GroupRow(title = list.data.optString("name", tr("Liste")), subtitle = shareLabel(sync, list), divider = divider,
                onLongClick = { menu = list }, glyph = Glyph.Cart, tint = listColor(list)) { state.push(Route.ListDetail(list.id)) }
        }
    }

    if (creating) {
        AlertDialog(tr("Neue Liste"), confirm = tr("Erstellen"), fields = listOf(AlertField(tr("z. B. Drogerie"))), onDismiss = { creating = false }) { values ->
            if (values[0].isNotBlank()) {
                val list = sync.put("list", JSONObject().put("name", values[0].trim()).put("grocery", true).put("order", Model.now()))
                state.push(Route.ListDetail(list.id))
            }
            creating = false
        }
    }
    menu?.let { list -> ListMenu(state, list, onRename = { renaming = list }, onMove = { moving = list }) { menu = null } }
    moving?.let { list -> MoveToFolderSheet(state, list) { moving = null } }
    renaming?.let { list ->
        AlertDialog(tr("Liste umbenennen"), confirm = tr("Sichern"), fields = listOf(AlertField(tr("Name"), list.data.optString("name"))),
            onDismiss = { renaming = null }) { values ->
            if (values[0].isNotBlank()) sync.update(list.id) { it.put("name", values[0].trim()) }
            renaming = null
        }
    }
}

@Composable
private fun ListMenu(state: AppState, list: SyncObject, onRename: () -> Unit, onMove: () -> Unit, onDone: () -> Unit) {
    val sync = state.sync
    ActionSheet(list.data.optString("name"), listOf(
        SheetAction(tr("Umbenennen")) { onRename() },
        SheetAction(tr("Verschieben nach …")) { onMove() },
        SheetAction(tr("Teilen …")) { state.push(Route.Share(list.id)) },
        archiveAction(state, list),
        SheetAction(if (list.data.optBoolean("grocery")) tr("Warengruppen ausschalten") else tr("Nach Warengruppen sortieren")) {
            sync.update(list.id) { it.put("grocery", !it.optBoolean("grocery")) }
        },
        SheetAction(tr("Liste löschen …"), destructive = true) { state.askDelete(list) },
    ), onDismiss = onDone)
}

@Composable
fun ListDetailScreen(state: AppState, listId: String, revision: Long) {
    val colors = palette
    val sync = state.sync
    val list = remember(revision, listId) { sync.get(listId) } ?: return
    val items = remember(revision, listId) { sync.all("item").filter { it.data.optString("list") == listId } }
    var showDone by remember { mutableStateOf(true) }
    var menu by remember { mutableStateOf(false) }
    var swiped by remember { mutableStateOf<String?>(null) }
    var renaming by rememberSaveable { mutableStateOf(false) }
    var draft by rememberSaveable { mutableStateOf("") }
    val focus = remember { FocusRequester() }
    val accent = listColor(list)

    val open = items.filter { !it.data.optBoolean("done") }.sortedBy { it.data.optDouble("order", it.updated) }
    val done = items.filter { it.data.optBoolean("done") }.sortedByDescending { it.updated }

    fun add() {
        val text = draft
        draft = ""
        val base = Model.now()
        text.lines().map { it.trim(' ', '-', '•', '\t') }.filter { it.isNotEmpty() }.forEachIndexed { index, line ->
            sync.put("item", JSONObject().put("list", listId).put("text", line).put("done", false)
                .put("order", base + index * 0.001).put("by", sync.userId), list.share)
        }
    }

    Column(Modifier.fillMaxSize().background(colors.background).imePadding()) {
        Box(Modifier.weight(1f)) {
            LargeTitleScreen(
                title = list.data.optString("name", tr("Liste")),
                subtitle = tr("{size} offen · ", "size" to open.size) + shareLabel(sync, list),
                backLabel = backLabel(state, tr("Listen")),
                onBack = { state.pop() },
                actions = { BarButton(Glyph.More, tr("Mehr")) { menu = true } },
            ) {
                if (items.isEmpty()) item { EmptyState(tr("Die Liste ist leer"), tr("Tippe unten einen Eintrag ein."), Glyph.Cart) }
                if (list.data.optBoolean("grocery")) {
                    val grouped = open.groupBy { it.data.optString("category").ifEmpty { Model.groceryCategory(it.data.optString("text")) } }
                    for (category in Model.categoryOrder) {
                        val group = grouped[category] ?: continue
                        section("cat-$category", header = tr(category)) {
                            group.forEachIndexed { index, item -> ItemRow(state, item, accent, swiped, { swiped = it }, index < group.lastIndex) }
                        }
                    }
                } else if (open.isNotEmpty()) {
                    section("open") { open.forEachIndexed { index, item -> ItemRow(state, item, accent, swiped, { swiped = it }, index < open.lastIndex) } }
                }
                if (done.isNotEmpty() && showDone) {
                    section("done", header = tr("Erledigt ({size})", "size" to done.size)) {
                        done.forEachIndexed { index, item -> ItemRow(state, item, accent, swiped, { swiped = it }, index < done.lastIndex) }
                    }
                }
            }
        }
        // Entry field at the bottom, like "Neue Erinnerung" in Reminders.
        Column(Modifier.fillMaxWidth().background(colors.bar)) {
            HorizontalDivider(thickness = 0.5.dp, color = colors.separator)
            Row(Modifier.fillMaxWidth().navigationBarsPadding().heightIn(min = 52.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(24.dp).clip(CircleShape).background(accent), contentAlignment = Alignment.Center) {
                    GlyphIcon(Glyph.Plus, onColor(accent), 12.dp)
                }
                Spacer(Modifier.width(12.dp))
                Box(Modifier.weight(1f)) {
                    if (draft.isEmpty()) Text(tr("Neuer Eintrag"), style = Type.body, color = colors.secondary)
                    BasicTextField(draft, { draft = it }, singleLine = true, textStyle = Type.body.copy(color = colors.label),
                        cursorBrush = SolidColor(accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { add() }),
                        modifier = Modifier.fillMaxWidth().focusRequester(focus))
                }
                if (draft.isNotBlank()) TextButton(tr("Hinzufügen"), color = accent) { add() }
            }
        }
    }

    if (menu) {
        ActionSheet(list.data.optString("name"), listOf(
            SheetAction(if (showDone) tr("Erledigte ausblenden") else tr("Erledigte einblenden")) { showDone = !showDone },
            SheetAction(tr("Erledigte löschen …"), destructive = true) { state.askClearDone(list) },
            SheetAction(if (list.data.optBoolean("grocery")) tr("Warengruppen ausschalten") else tr("Nach Warengruppen sortieren")) {
                sync.update(list.id) { it.put("grocery", !it.optBoolean("grocery")) }
            },
            SheetAction(tr("Farbe ändern")) {
                val index = LIST_COLORS.indexOfFirst { it.first == list.data.optString("color") }
                sync.update(list.id) { it.put("color", LIST_COLORS[(index + 1).mod(LIST_COLORS.size)].first) }
            },
            SheetAction(tr("Teilen …")) { state.push(Route.Share(list.id)) },
            SheetAction(tr("Umbenennen")) { renaming = true },
        )) { menu = false }
    }
    if (renaming) {
        AlertDialog(tr("Liste umbenennen"), confirm = tr("Sichern"), fields = listOf(AlertField(tr("Name"), list.data.optString("name"))),
            onDismiss = { renaming = false }) { values ->
            if (values[0].isNotBlank()) sync.update(list.id) { it.put("name", values[0].trim()) }
            renaming = false
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ItemRow(state: AppState, item: SyncObject, accent: Color, swiped: String?, onSwiped: (String?) -> Unit, divider: Boolean) {
    val colors = palette
    val sync = state.sync
    val doneFlag = item.data.optBoolean("done")
    var editing by rememberSaveable(item.id) { mutableStateOf(false) }
    var text by rememberSaveable(item.id, item.data.optString("text")) { mutableStateOf(item.data.optString("text")) }
    // Also when the field or the list is left without „Fertig“ (7ff133c8); emptied and left, the old text stays.
    fun finish() {
        if (!editing) return
        editing = false
        if (text.isBlank()) text = item.data.optString("text")
        else if (text.trim() != sync.get(item.id)?.data?.optString("text")) sync.update(item.id) { it.put("text", text.trim()); it.remove("category") }
    }
    val leave by rememberUpdatedState(::finish)
    // Like the notes (card 3950bd32): the swipe shows the button, the tap deletes.
    SwipeRow(item.id, swiped, onSwiped, leading = null, trailing = listOf(SwipeAction(tr("Löschen"), Glyph.Trash, SWIPE_RED) { state.deleteItem(item) })) {
        Column(Modifier.background(colors.surface)) {
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(start = 14.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                CheckCircleIcon(doneFlag, accent, colors.tertiary, 26.dp, Modifier.clip(CircleShape).clickable {
                    sync.update(item.id) { data -> data.put("done", !doneFlag); if (!doneFlag) data.put("done_by", sync.userId) else data.remove("done_by") }
                })
                Spacer(Modifier.width(12.dp))
                if (editing) {
                    val focus = remember { FocusRequester() }; var focused by remember { mutableStateOf(false) }
                    BasicTextField(text, { text = it }, singleLine = true, textStyle = Type.body.copy(color = colors.label),
                        cursorBrush = SolidColor(accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = {
                            if (text.isBlank()) { editing = false; state.deleteItem(item) } else finish()
                        }),
                        modifier = Modifier.weight(1f).focusRequester(focus).onFocusChanged { if (it.isFocused) focused = true else if (focused) leave() })
                    androidx.compose.runtime.DisposableEffect(Unit) { onDispose { leave() } }
                    androidx.compose.runtime.LaunchedEffect(Unit) { focus.requestFocus() }
                } else {
                    Text(item.data.optString("text"), style = Type.body,
                        color = if (doneFlag) colors.secondary else colors.label,
                        textDecoration = if (doneFlag) TextDecoration.None else null,
                        modifier = Modifier.weight(1f).clickable { editing = true }.padding(vertical = 12.dp))
                }
                val by = item.data.optInt("by")
                if (by != 0 && by != sync.userId && item.share != null) {
                    Text(sync.userName(by).take(1), style = Type.caption, color = colors.label,
                        modifier = Modifier.clip(CircleShape).background(accent.copy(alpha = 0.25f)).padding(horizontal = 7.dp, vertical = 2.dp))
                }
            }
            if (divider) HorizontalDivider(Modifier.padding(start = 52.dp), 0.5.dp, colors.separator)
        }
    }
}

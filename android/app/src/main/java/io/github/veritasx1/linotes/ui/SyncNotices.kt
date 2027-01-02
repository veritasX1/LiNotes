package io.github.veritasx1.linotes.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.data.StateFile
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.i18n.trn
import kotlinx.coroutines.delay

/** What has to be said about the data itself: a damaged file (card a8302e6f), copies made because two versions could not be combined
 *  (card bb77f3d7) or the original is out of reach (card 8c843b1c). Twin of tell_load_problem and tell_copies in window.py. */
@Composable
fun SyncNotices(state: AppState) {
    val sync = state.sync
    val damage by sync.damage.collectAsState()
    val news by sync.news.collectAsState()
    val older by sync.olderBackup.collectAsState()
    damage?.let { found ->
        val what = if (found == StateFile.Found.OLDER.name) tr("LiNotes hat deshalb die vorige Fassung geöffnet. Prüfe bitte, ob deine letzten Änderungen da sind.")
        else tr("Auch die vorige Fassung ließ sich nicht öffnen. Was auf deinem Server liegt, ist nach dem Anmelden wieder da.")
        AlertDialog(tr("Die Notizen-Datei auf diesem Gerät war beschädigt"), what + "\n\n" + tr("Die beschädigte Datei wurde nicht gelöscht."),
            tr("OK"), cancel = false, onDismiss = { sync.damageSeen() }) { sync.damageSeen() }
        return
    }
    if (older) {
        AlertDialog(tr("Auf dem Server liegt ein älterer Stand"),
            tr("Auf dem Server wurde eine Sicherung eingespielt. LiNotes schickt noch einmal, was auf diesem Gerät neuer ist. Öffne LiNotes bitte auch auf deinen anderen Geräten. Was du gelöscht hast, kann wieder auftauchen. Lösch es dann noch einmal."),
            tr("OK"), cancel = false, onDismiss = { sync.olderBackup.value = false }) { sync.olderBackup.value = false }
        return
    }
    news.firstOrNull()?.let { text -> AlertDialog(text, null, tr("OK"), cancel = false, onDismiss = { sync.newsSeen(text) }) { sync.newsSeen(text) } }
}

/** A line above the tabs while something is not safe yet: refused by the server, or not written because the storage is full.
 *  Where somebody writes ([onlyUnsaved], at the top, so that the keyboard does not cover it) only the full storage is said (d3346941). */
@Composable
fun SyncBanner(state: AppState, onlyUnsaved: Boolean = false) {
    val sync = state.sync
    val colors = palette
    val refused by sync.rejectedCount.collectAsState()
    val count = if (onlyUnsaved) 0 else refused
    val unsaved by sync.unsaved.collectAsState()
    val stranger by sync.stranger.collectAsState()
    var asked by remember { mutableStateOf(false) }
    var open by remember { mutableStateOf(false) }
    if (count > 0 || unsaved) Row(
        Modifier.fillMaxWidth().background(colors.surface).then(if (onlyUnsaved) Modifier.statusBarsPadding() else Modifier)
            .clickable(enabled = count > 0) { open = true }.padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(if (unsaved) tr("Der Speicher ist voll. Deine letzten Änderungen sind noch nicht gesichert. Gib Speicherplatz frei und lass LiNotes so lange offen.")
            else trn("Eine Änderung wurde nicht übertragen", "{n} Änderungen wurden nicht übertragen", count),
            style = Type.subheadline, color = if (unsaved) colors.red else colors.label, modifier = Modifier.weight(1f))
        if (count > 0) {
            Spacer(Modifier.width(12.dp))
            Text(tr("Ansehen"), style = Type.subheadline, color = colors.accentText)
        }
    }
    // As long as this lasts, nothing written here reaches anybody else. The window comes by itself once, then a tap opens it.
    if (stranger && !onlyUnsaved) Row(Modifier.fillMaxWidth().background(colors.surface).clickable { asked = true }.padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(tr("Kein Abgleich: Der Server kennt deinen Account nicht."), style = Type.subheadline, color = colors.red, modifier = Modifier.weight(1f))
        Spacer(Modifier.width(12.dp))
        Text(tr("Ansehen"), style = Type.subheadline, color = colors.accentText)
    }
    LaunchedEffect(stranger) { if (!stranger) { asked = false; sync.strangerTold = false } else if (!sync.strangerTold) { sync.strangerTold = true; asked = true } }
    if (asked && stranger) {
        val titles = remember { sync.all("note").count { it.evicted } }
        val still = tr("Der Server kennt deinen Account immer noch nicht.")
        var ready by remember { mutableStateOf(sync.mayAsk()) }
        LaunchedEffect(Unit) { while (!ready) { delay(1_000); ready = sync.mayAsk() } }
        AlertDialog(tr("Der Server kennt deinen Account nicht"),
            tr("LiNotes hat auf diesem Gerät nichts gelöscht. Du kannst weiterschreiben, aber gerade wird nichts abgeglichen. Frag die Person, die den Server betreibt: Vielleicht ist nach einem Update der falsche Datenordner eingetragen, oder dein Account wurde gelöscht. Melde dich bis dahin nicht ab, sonst verlierst du die Notizen auf diesem Gerät.") +
                (if (titles == 0) "" else "\n\n" + trn("Von einer Notiz ist hier nur der Titel. Ihr Text liegt auf dem Server.", "Von {n} Notizen ist hier nur der Titel. Ihr Text liegt auf dem Server.", titles)),
            tr("Erneut versuchen"), dismiss = tr("OK"), confirmEnabled = ready, onDismiss = { asked = false }) {
            asked = false
            sync.launch { if (!sync.askAgain()) state.toastLater(still) }
        }
    }
    if (open) RejectedSheet(sync) { open = false }
}

@Composable
private fun RejectedSheet(sync: SyncEngine, onDone: () -> Unit) {
    var discard by remember { mutableStateOf<String?>(null) }
    val reasons = mapOf("too-large" to tr("Zu groß für den Server"), "forbidden" to tr("Du hast auf dem Server keinen Zugriff"),
        "unreadable" to tr("Lässt sich auf diesem Gerät nicht öffnen"))
    val chosen = discard
    // The sheet closes itself before it calls the action: a discard asks first, everything else ends here.
    if (chosen == null) ActionSheet(
        tr("Der Server hat diese Änderungen abgelehnt. Sie bleiben auf diesem Gerät, bis du entscheidest. Tippe auf eine, um sie zu verwerfen."),
        listOf(SheetAction(tr("Erneut versuchen")) { sync.retryRejected(); onDone() }) + sync.rejected().take(6).map { item ->
            SheetAction(item.title.ifEmpty { tr("Ohne Titel") }.take(24) + " · " + (reasons[item.reason] ?: tr("Vom Server nicht angenommen")), destructive = true) { discard = item.id }
        }, dismissAfter = true, onDismiss = onDone)
    else AlertDialog(tr("Deine Änderung verwerfen?"), tr("Danach gilt wieder die Fassung auf dem Server. Gibt es dort keine, ist der Eintrag weg."),
        tr("Verwerfen"), destructive = true, onDismiss = { discard = null }) { sync.discardRejected(chosen); onDone() }
}

package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

/** One running upload: name, percent and a bar – so nobody attaches the same photo twice. */
@Composable
fun UploadRow(upload: AppState.Upload, modifier: Modifier = Modifier) {
    val colors = palette
    upload.again?.let { again ->
        Column(modifier) {
            Text(tr("Für „{name}“ ist kein Platz auf dem Gerät. Die Datei ist weg, sobald du LiNotes beendest. Schaff Platz und versuch es noch einmal.", "name" to upload.name),
                style = Type.subheadline, color = colors.label)
            Text(tr("Noch einmal"), style = Type.subheadline, color = colors.accentText, modifier = Modifier.clickable(onClick = again).padding(vertical = 12.dp))
        }
        return
    }
    Column(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlyphIcon(Glyph.Export, colors.accentText, 18.dp)
            Spacer(Modifier.width(8.dp))
            Text(tr("„{name}“ wird hochgeladen", "name" to upload.name), style = Type.subheadline, color = colors.label,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            Spacer(Modifier.width(8.dp))
            Text("${(upload.progress * 100).toInt()} %", style = Type.subheadline, color = colors.secondary)
        }
        Spacer(Modifier.height(6.dp))
        LinearProgressIndicator(
            progress = { upload.progress },
            modifier = Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)),
            color = colors.accent, trackColor = colors.fill, strokeCap = StrokeCap.Round, gapSize = 0.dp,
            drawStopIndicator = {},
        )
    }
}

/** Floating above everything of the main window while uploads run (the app stays usable). */
@Composable
fun UploadBanner(state: AppState, modifier: Modifier = Modifier) {
    if (state.uploads.isEmpty()) return
    val colors = palette
    Column(
        modifier.padding(horizontal = 16.dp).fillMaxWidth()
            .shadow(8.dp, RoundedCornerShape(14.dp)).clip(RoundedCornerShape(14.dp)).background(colors.surface)
            .padding(horizontal = 14.dp, vertical = 12.dp),
    ) {
        state.uploads.forEachIndexed { index, upload ->
            if (index > 0) Spacer(Modifier.height(10.dp))
            UploadRow(upload)
        }
    }
}

/** The uploads going to one place (e.g. a card's attachments), as rows of a form section. */
@Composable
fun UploadRows(state: AppState, target: String) {
    state.uploads.filter { it.target == target }.forEach { upload ->
        UploadRow(upload, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp))
    }
    WaitingRows(state, target.substringBefore('/'), target.substringAfter('/'))
}

/** Attached, but not on the server yet: it can be looked at and listened to here, and goes up by itself. */
@Composable
fun WaitingRows(state: AppState, to: String, list: String) {
    val colors = palette
    val revision by state.sync.revision.collectAsStateCompat()
    val running = state.uploads.mapNotNull { it.kept }
    val items = remember(revision, to, list) { state.sync.waiting.of(to, list) }.filter { it.name !in running }
    var removing by remember { mutableStateOf<String?>(null) }
    items.forEach { item ->
        Row(Modifier.fillMaxWidth().clickable(onClickLabel = tr("Öffnen")) { state.lookAt(item) }.heightIn(min = 44.dp).padding(start = 16.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically) {
            GlyphIcon(Glyph.Export, colors.secondary, 18.dp)
            Column(Modifier.weight(1f).padding(horizontal = 10.dp)) {
                Text(item.title, style = Type.subheadline, color = colors.label)
                Text(tr("Noch nicht auf dem Server, aber auf diesem Gerät. LiNotes versucht es von selbst weiter."), style = Type.footnote, color = colors.secondary)
            }
            Box(Modifier.size(44.dp).clickable(onClickLabel = tr("Löschen")) { removing = item.name }.semantics { contentDescription = tr("„{name}“ löschen", "name" to item.title) },
                contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 14.dp) }
        }
    }
    items.firstOrNull { it.name == removing }?.let { item ->
        RemoveQuestion(item.title, tr("Die Datei ist nur auf diesem Gerät und wird endgültig gelöscht."), onDismiss = { removing = null }) { removing = null; state.sync.waiting.remove(item) }
    }
}

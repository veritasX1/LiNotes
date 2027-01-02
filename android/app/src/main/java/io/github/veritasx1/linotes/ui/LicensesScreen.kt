package io.github.veritasx1.linotes.ui

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.i18n.tr
import org.json.JSONObject

/** LiNotes' own licence and everything the app ships, each with its full text (card e33723b6) – from shared/lizenzen
 *  (tools/lizenzen.py), the same file the Ubuntu about dialog reads. */
@Composable
fun LicensesScreen(state: AppState) {
    val context = LocalContext.current
    val colors = palette
    val data = remember { JSONObject(context.assets.open("lizenzen/lizenzen.json").use { it.readBytes().decodeToString() }) }
    val texts = data.getJSONObject("texts")
    var open by rememberSaveable { mutableStateOf<String?>(null) }
    val app = data.getJSONObject("app")
    val libraries = data.getJSONArray("android").let { list -> (0 until list.length()).map { list.getJSONObject(it) } }
    val shown = open
    androidx.activity.compose.BackHandler(enabled = shown != null) { open = null }
    if (shown != null) {
        val text = if (shown == app.getString("name")) app.getString("text") else libraries.first { it.getString("name") == shown }.getString("text")
        // One item per paragraph: the GPL is long, drawn as a single text it would hold up the scrolling.
        val paragraphs = remember(text) { texts.getString(text).trim().split("\n\n") }
        LargeTitleScreen(title = shown, backLabel = tr("Lizenzen"), onBack = { open = null }) {
            paragraphs.forEachIndexed { index, paragraph ->
                item(key = "text-$index") { Text(paragraph, style = Type.footnote, color = colors.label, modifier = Modifier.padding(horizontal = 16.dp, vertical = 5.dp)) }
            }
        }
        return
    }
    LargeTitleScreen(title = tr("Lizenzen"), backLabel = tr("Einstellungen"), onBack = { state.pop() }) {
        section("app", footer = tr("LiNotes ist freie Software: Du darfst es unter den Bedingungen der GNU General Public License, Version 3 oder später, weitergeben und verändern.")) {
            GroupRow(app.getString("name"), subtitle = app.getString("copyright") + " · " + app.getString("license"), divider = false) { open = app.getString("name") }
        }
        section("libraries", header = tr("Mitgelieferte Bibliotheken")) {
            libraries.forEachIndexed { index, library ->
                GroupRow(library.getString("name"), subtitle = listOf(library.getString("version"), library.getString("license")).filter { it.isNotEmpty() }.joinToString(" · "),
                    divider = index < libraries.lastIndex) { open = library.getString("name") }
            }
        }
    }
}

package io.github.veritasx1.linotes.ui

import androidx.compose.runtime.Composable
import io.github.veritasx1.linotes.i18n.tr

/** Opening an address from a note or card: the usual kinds at once, any other only after asking, with the whole address in view. A
 *  link card shows the title whoever made it has chosen. Twin of links.py. */
object Links {
    val USUAL = setOf("http", "https", "mailto", "tel", "limail", "lical", "linotes")
    private val KIND = Regex("([A-Za-z][A-Za-z0-9+.-]*):.*", RegexOption.DOT_MATCHES_ALL)
    private val UNSEEN = setOf(CharCategory.CONTROL, CharCategory.FORMAT, CharCategory.SURROGATE, CharCategory.PRIVATE_USE,
        CharCategory.UNASSIGNED, CharCategory.LINE_SEPARATOR, CharCategory.PARAGRAPH_SEPARATOR)

    /** What is opened, and shown before: without signs nobody sees. */
    fun address(text: String): String {
        val seen = buildString {
            text.codePoints().forEach { sign ->
                val kind = Character.getType(sign)
                if (sign == ' '.code || kind != Character.SPACE_SEPARATOR.toInt() && UNSEEN.none { it.value == kind }) appendCodePoint(sign)
            }
        }.trim()
        return if (seen.startsWith("www.", ignoreCase = true)) "https://$seen" else seen
    }

    /** For the question: of a very long one the beginning and the end, and that something is missing between them. */
    fun shown(address: String): String = if (address.length <= 2000) address else
        address.take(1500) + "\n\n" + tr("… {n} Zeichen ausgelassen …", "n" to (address.length - 1900)) + "\n\n" + address.takeLast(400)

    fun isUsual(address: String) = KIND.matchEntire(address)?.groupValues?.get(1)?.lowercase() in USUAL
}

@Composable
fun LinkQuestion(state: AppState) {
    val address = state.askedLink ?: return
    AlertDialog(tr("Diese Adresse öffnen?"), tr("Das ist keine gewöhnliche Webadresse. Sie kann eine Datei oder ein anderes Programm öffnen.") + "\n\n" + Links.shown(address),
        tr("Öffnen"), onDismiss = { state.askedLink = null }) { state.askedLink = null; state.launchLink(address) }
}

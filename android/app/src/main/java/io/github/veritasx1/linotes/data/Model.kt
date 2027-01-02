package io.github.veritasx1.linotes.data

import io.github.veritasx1.linotes.i18n.I18n
import io.github.veritasx1.linotes.i18n.tr

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/** Helpers shared by the screens, mirroring linux/linotes/model.py. */
object Model {
    // --- templates (Vorlagen), the same as model.py ---
    private val WEEKDAY_NAMES = listOf(tr("Montag"), tr("Dienstag"), tr("Mittwoch"), tr("Donnerstag"), tr("Freitag"), tr("Samstag"), tr("Sonntag"))
    private val PLACEHOLDER = Regex("\\{\\{(Datum|Uhrzeit|Wochentag)\\}\\}")
    private fun t(kind: String, text: String = "") = JSONObject().put("t", kind).put("x", text)

    /** Shipped templates: key, name, blocks (fresh copies on every call). */
    val BUILTIN_TEMPLATES: List<Triple<String, String, List<JSONObject>>> get() = listOf(
        Triple("besprechung", tr("Besprechung"), listOf(t("title", tr("Besprechung {{Datum}}")), t("body", tr("{{Wochentag}}, {{Datum}}, {{Uhrzeit}} Uhr")),
            t("heading", tr("Teilnehmer")), t("bullet"), t("heading", tr("Themen")), t("number"), t("heading", tr("Beschlüsse")), t("body"),
            t("heading", tr("Aufgaben")), t("check"))),
        Triple("protokoll", tr("Protokoll"), listOf(t("title", tr("Protokoll {{Datum}}")), t("body", tr("Ort: ")), t("body", tr("Anwesend: ")),
            t("heading", tr("Verlauf")), t("body"), t("heading", tr("Ergebnisse")), t("bullet"))),
        Triple("reise", tr("Reisecheckliste"), listOf(t("title", tr("Packliste")), t("heading", tr("Dokumente")), t("check", tr("Ausweis oder Reisepass")),
            t("check", tr("Tickets")), t("check", tr("Versicherungskarte")), t("heading", tr("Kleidung")), t("check"), t("heading", tr("Technik")),
            t("check", tr("Ladegerät")), t("check", tr("Kopfhörer")), t("heading", tr("Vor der Abreise")), t("check", tr("Pflanzen gießen")),
            t("check", tr("Fenster schließen")))),
        Triple("tagebuch", tr("Tagebuch"), listOf(t("title", tr("{{Wochentag}}, {{Datum}}")), t("body"))),
    )

    /** A copy of the blocks with {{Datum}}, {{Uhrzeit}}, {{Wochentag}} filled in; formatting spans move with the text. */
    fun fillTemplate(blocks: List<JSONObject>, now: java.time.LocalDateTime): List<JSONObject> {
        val values = mapOf("Datum" to Dates.full(now.toLocalDate()),
            "Uhrzeit" to "%02d:%02d".format(now.hour, now.minute), "Wochentag" to WEEKDAY_NAMES[now.dayOfWeek.value - 1])
        return blocks.map { original ->
            val block = JSONObject(original.toString())
            val text = block.optString("x")
            val matches = PLACEHOLDER.findAll(text).toList()
            if (matches.isEmpty()) return@map block
            val out = StringBuilder()
            var last = 0
            val shifts = mutableListOf<Pair<Int, Int>>()   // (end of placeholder, change in length)
            for (match in matches) {
                out.append(text, last, match.range.first)
                val value = values.getValue(match.groupValues[1])
                out.append(value)
                shifts.add(match.range.last + 1 to value.length - match.value.length)
                last = match.range.last + 1
            }
            out.append(text.substring(last))
            block.put("x", out.toString())
            block.optJSONArray("s")?.let { spans ->
                for (i in 0 until spans.length()) {
                    val span = spans.optJSONArray(i) ?: continue
                    for (position in 0..1) {
                        val at = span.optInt(position)
                        span.put(position, at + shifts.filter { at >= it.first }.sumOf { it.second })
                    }
                }
            }
            block
        }
    }

    const val FOOTNOTE = "fn:"

    /** The text of a footnote span ("fn:<text>") – a Profi-Funktion – otherwise null. */
    fun footnoteText(name: String?): String? = if (name != null && name.startsWith(FOOTNOTE)) name.substring(FOOTNOTE.length) else null

    /** The footnote texts of a note in reading order (as numbered in the text) – the same as model.footnotes. */
    fun footnotes(blocks: List<org.json.JSONObject>): List<String> = blocks.flatMap { block ->
        val spans = block.optJSONArray("s") ?: return@flatMap emptyList<String>()
        (0 until spans.length()).mapNotNull { spans.optJSONArray(it) }.filter { it.length() == 3 }.sortedBy { it.optInt(0) }
            .mapNotNull { footnoteText(it.optString(2)) }
    }

    /** In the archive (notes, lists, boards, plans) – a mark on the object, so for everyone it is shared with. */
    fun archived(obj: SyncObject?): Boolean = obj?.data?.has("archived") == true

    fun setArchived(data: org.json.JSONObject, on: Boolean) { if (on) data.put("archived", now()) else data.remove("archived") }

    fun setArchived(sync: SyncEngine, id: String, on: Boolean) { sync.update(id) { setArchived(it, on) } }

    /** Everything a card can be found by: id, title, notes, impact, verification, version, commits,
     *  file and evidence names, the person in charge – lower case (the same as model.card_search_text). */
    fun cardSearchText(card: SyncObject, userName: ((Int) -> String)? = null): String {
        val data = card.data
        val parts = mutableListOf(card.id)
        for (key in listOf("title", "notes", "impact", "verification", "version")) data.optString(key).takeIf { it.isNotEmpty() && it != "null" }?.let { parts.add(it) }
        data.optJSONArray("commits")?.let { list -> for (i in 0 until list.length()) list.optJSONObject(i)?.let { parts.add(it.optString("h") + " " + it.optString("m")) } }
        for (key in listOf("files", "evidence")) data.optJSONArray(key)?.let { list -> for (i in 0 until list.length()) list.optJSONObject(i)?.optString("n")?.let { parts.add(it) } }
        if (userName != null && data.has("assignee") && !data.isNull("assignee")) parts.add(userName(data.optInt("assignee")))
        return parts.joinToString(" ").lowercase()
    }
    /**
     * Card comments ("[Name dd.mm. HH:MM] text", as linotes-cli and the team write them): each person's head in the
     * colour the board gives them (way C, card 8f29c4b8). Only shown – the notes stay plain text.
     * Keys as the text colours of notes, plus a dark yellow; without any the board looks as before. Twin of Ubuntu's.
     */
    val COMMENT_COLORS = linkedMapOf("purple" to 0xFF9B51E0, "pink" to 0xFFE0457F, "orange" to 0xFFE07A00,
        "mint" to 0xFF12A594, "blue" to 0xFF1C8CE0, "yellow" to 0xFFB88A00)
    private val COMMENT_HEAD = Regex("""\[([^\[\]\n]+?) \d{2}\.\d{2}\. \d{2}:\d{2}\]""")

    data class CommentHead(val start: Int, val end: Int, val name: String)

    /** The comment heads in [text] – at a line's start only, unless the lines were joined (the card's preview). */
    fun commentHeads(text: String?, lineStart: Boolean = true): List<CommentHead> =
        COMMENT_HEAD.findAll(text ?: "").filter { !lineStart || it.range.first == 0 || text!![it.range.first - 1] == '\n' }
            .map { CommentHead(it.range.first, it.range.last + 1, it.groupValues[1]) }.toList()

    /** {name: ARGB} the board gives the people who comment; empty = nothing coloured. */
    fun commentColors(sync: SyncEngine, boardId: String?): Map<String, Long> {
        val chosen = boardId?.let { sync.get(it) }?.data?.optJSONObject("colors") ?: return emptyMap()
        return chosen.keys().asSequence().mapNotNull { name -> COMMENT_COLORS[chosen.optString(name)]?.let { name to it } }.toMap()
    }

    /** Who can get a colour: the board's people and everyone who commented on one of its cards. */
    fun commentNames(sync: SyncEngine, boardId: String): List<String> {
        val board = sync.get(boardId) ?: return emptyList()
        val names = (sync.shareMembers(board.share) + sync.userId).map(sync::userName).toMutableSet()
        for (card in sync.all("card")) if (card.data.optString("board") == boardId) names += commentHeads(card.data.optString("notes")).map { it.name }
        names -= "?"
        return names.sortedBy { it.lowercase() }
    }


    /** Every word of the query is somewhere in the card. */
    fun cardMatches(card: SyncObject, query: String, userName: ((Int) -> String)? = null): Boolean {
        val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.isEmpty()) return true
        val text = cardSearchText(card, userName)
        return words.all { it in text }
    }


    /** Levels with "/" (3644f8a0): #projekt/linotes. Same as TAG in Ubuntu's model.py. */
    private val tagPattern = Regex("(?<![\\w#/])#(\\p{L}[\\p{L}\\p{N}_-]{0,40}(?:/[\\p{L}\\p{N}_-]{1,40})*)")

    fun blocks(note: SyncObject): JSONArray = note.data.optJSONArray("body") ?: JSONArray()

    /** Also when only its title is on the phone: a locked note has no preview, every other one does. */
    fun isLocked(note: SyncObject) = note.data.has("enc") || note.evicted && !note.data.has("preview")

    fun blocksTitle(blocks: JSONArray): String {
        for (index in 0 until blocks.length()) {
            val text = blocks.optJSONObject(index)?.optString("x")?.trim().orEmpty()
            if (text.isNotEmpty()) return text.take(120)
        }
        return ""
    }

    fun title(note: SyncObject): String {
        // Locked notes keep their title visible, like in Apple's Notes.
        if (isLocked(note)) return note.data.optString("title").ifEmpty { tr("Gesperrte Notiz") }
        val body = blocks(note)
        for (index in 0 until body.length()) {
            val text = body.optJSONObject(index)?.optString("x")?.trim().orEmpty()
            if (text.isNotEmpty()) return text.take(120)
        }
        return note.data.optString("title").ifEmpty { tr("Neue Notiz") }
    }

    fun preview(note: SyncObject): String {
        if (isLocked(note)) return ""
        if (note.evicted) return note.data.optString("preview")
        val body = blocks(note)
        val lines = (0 until body.length()).mapNotNull { body.optJSONObject(it)?.optString("x")?.trim() }.filter { it.isNotEmpty() }
        return lines.drop(1).joinToString(" ").take(160)
    }

    fun image(note: SyncObject): String? {
        if (isLocked(note)) return null
        val body = blocks(note)
        for (index in 0 until body.length()) {
            val block = body.optJSONObject(index) ?: continue
            if (block.optString("t") == "image" && block.optString("f").isNotEmpty()) return block.optString("f")
        }
        return null
    }

    const val NOTE_LINK = "n:"

    /** The note id of a note link span ("n:<id>"), otherwise null. */
    fun linkTarget(spanName: String): String? = if (spanName.startsWith(NOTE_LINK)) spanName.substring(NOTE_LINK.length) else null

    /** A link to a heading (694eaa2d): on the same stretch as the note link lies a second span with the text of the heading.
     *  Older versions do not know it and open the note at its top. */
    const val HEADING_LINK = "nh:"

    /** The heading a note link from [start] to [end] leads to, null: the note itself. */
    fun headingOf(spans: JSONArray, start: Int, end: Int): String? = (0 until spans.length()).firstNotNullOfOrNull { index ->
        spans.optJSONArray(index)?.takeIf { it.optInt(0) == start && it.optInt(1) == end && it.optString(2).startsWith(HEADING_LINK) }
            ?.optString(2)?.substring(HEADING_LINK.length)?.ifEmpty { null }
    }

    fun linkText(title: String, heading: String?) = if (heading == null) title else "$title › $heading"

    class HeadingChoice(val note: SyncObject, val heading: String)

    /** Headings offered after typing ">>": from two letters on those that contain them; "Reise#Pack" looks for "Pack" in the
     *  notes called "Reise". What is locked is not offered. */
    fun headingChoices(notes: List<SyncObject>, query: String, limit: Int = 8): List<HeadingChoice> {
        val part = query.substringAfter('#', query).trim().lowercase()
        val within = if ('#' in query) query.substringBefore('#').trim().lowercase() else ""
        if ('#' !in query && part.length < 2) return emptyList()
        return notes.asSequence().filter { !it.data.has("trashed") && !isLocked(it) && (within.isEmpty() || within in title(it).lowercase() || aliases(it).any { name -> within in name.lowercase() }) }
            .sortedByDescending { modified(it) }.flatMap { note ->
                val body = blocks(note)
                (0 until body.length()).asSequence().mapNotNull { body.optJSONObject(it) }.filter { it.optString("t") == "heading" || it.optString("t") == "subheading" }
                    .map { it.optString("x").trim() }.filter { it.isNotEmpty() && part in it.lowercase() }.distinct().map { HeadingChoice(note, it) }
            }.take(limit).toList()
    }

    /** Note links show the current title of the linked note (like Apple's Notes); a gone
     *  note (titleOf returns null) keeps the old text. Returns the block itself if nothing changed. */
    const val MENTION = "m:"

    /** The user id of an @-mention span ("m:<id>"), otherwise null. */
    fun mentionTarget(spanName: String): Int? = if (spanName.startsWith(MENTION)) spanName.substring(MENTION.length).toIntOrNull() else null

    /** How often [userId] is @-mentioned in the blocks (for notifications). */
    fun mentionsOf(blocks: JSONArray, userId: Int): Int {
        var count = 0
        for (index in 0 until blocks.length()) {
            val spans = blocks.optJSONObject(index)?.optJSONArray("s") ?: continue
            for (spanIndex in 0 until spans.length()) if (mentionTarget(spans.optJSONArray(spanIndex)?.optString(2).orEmpty()) == userId) count++
        }
        return count
    }

    fun refreshNoteLinks(block: JSONObject, titleOf: (String) -> String?, nameOf: (Int) -> String? = { null }): JSONObject {
        val spans = block.optJSONArray("s") ?: return block
        var text = block.optString("x")
        val links = mutableListOf<Triple<Int, Int, String>>()
        for (index in 0 until spans.length()) {
            val span = spans.optJSONArray(index) ?: continue
            val target = linkTarget(span.optString(2))
            val person = mentionTarget(span.optString(2))
            val start = span.optInt(0).coerceIn(0, text.length)
            val end = span.optInt(1).coerceIn(start, text.length)
            val title = when {
                target != null -> titleOf(target)?.let { linkText(it, headingOf(spans, span.optInt(0), span.optInt(1))) }
                person != null -> nameOf(person)?.takeIf { it != "?" }?.let { "@$it" }
                else -> null
            } ?: continue
            if (title != text.substring(start, end)) links.add(Triple(start, end, title))
        }
        if (links.isEmpty()) return block
        val list = (0 until spans.length()).mapNotNull { spans.optJSONArray(it) }.filter { it.length() == 3 }
            .map { arrayOf<Any>(it.optInt(0), it.optInt(1), it.optString(2)) }
        // Back to front, so the offsets of earlier links stay valid.
        for ((start, end, title) in links.sortedByDescending { it.first }) {
            text = text.substring(0, start) + title + text.substring(end)
            val delta = title.length - (end - start)
            for (span in list) {
                val from = span[0] as Int
                val to = span[1] as Int
                span[0] = if (from >= end) from + delta else if (from > start) start else from
                span[1] = if (to >= end) to + delta else if (to > start) start + title.length else to
            }
        }
        val result = JSONArray()
        list.filter { (it[0] as Int) < (it[1] as Int) }.sortedWith(compareBy({ it[0] as Int }, { it[1] as Int }))
            .forEach { result.put(JSONArray().put(it[0]).put(it[1]).put(it[2])) }
        return JSONObject(block.toString()).put("x", text).put("s", result)
    }

    /** Notes offered after typing ">>": newest first, filtered by the typed text. */
    fun linkChoices(notes: List<SyncObject>, exclude: String?, query: String, limit: Int = 8): List<SyncObject> {
        val needle = query.trim().lowercase()
        return notes.filter { it.id != exclude && !it.data.has("trashed") && (needle.isEmpty() || needle in title(it).lowercase() || aliases(it).any { name -> needle in name.lowercase() }) }
            .sortedByDescending { modified(it) }.take(limit)
    }

    // Other names a note is found by (40fa387d): "aliases", a list of texts.
    private const val ALIASES_MAX = 10
    private const val ALIAS_LENGTH = 80

    private fun cleanAliases(names: Sequence<String>): List<String> =
        names.map { it.replace(Regex("\\s+"), " ").trim().take(ALIAS_LENGTH).trim() }.filter { it.isNotEmpty() }.distinctBy { it.lowercase() }.take(ALIASES_MAX).toList()

    fun aliases(note: SyncObject): List<String> =
        note.data.optJSONArray("aliases")?.let { list -> cleanAliases((0 until list.length()).asSequence().mapNotNull { list.opt(it) as? String }) }.orEmpty()

    /** The names as typed, with commas between them; none: the note has no such field. */
    fun setAliases(data: JSONObject, typed: String) {
        val names = cleanAliases(typed.splitToSequence(',', '\n'))
        if (names.isEmpty()) data.remove("aliases") else data.put("aliases", JSONArray(names))
    }

    /** Is the note found by [query]: in its text, its title or its other names? */
    fun noteMatches(note: SyncObject, query: String): Boolean =
        text(note).contains(query, true) || title(note).contains(query, true) || aliases(note).any { it.contains(query, true) }

    fun text(note: SyncObject): String {
        val body = blocks(note)
        return (0 until body.length()).joinToString("\n") { body.optJSONObject(it)?.optString("x").orEmpty() }
    }

    fun tags(note: SyncObject): Set<String> {
        if (isLocked(note)) return emptySet()
        return tagPattern.findAll(text(note)).map { it.groupValues[1].lowercase() }.toSet()
    }

    /** Is [tag] the tag [wanted] or one below it? #projekt has #projekt/linotes in it, but not #projekte. */
    fun tagWithin(tag: String, wanted: String) = tag == wanted || tag.startsWith("$wanted/")

    /** The tags as a tree: each top level with everything below it, sorted. A top level nobody wrote by itself is there all the same. */
    fun tagTree(tags: Set<String>): List<Pair<String, List<String>>> = tags.groupBy { it.substringBefore("/") }.toSortedMap().map { (top, all) ->
        // the levels in between, too: #a/b/c alone gives a, a/b, a/b/c
        top to all.flatMap { tag -> tag.indices.filter { tag[it] == '/' }.map { tag.substring(0, it) } + tag }.filter { it != top }.toSortedSet().toList()
    }

    /** The note for [day] (34ea608b): known by its field "day", so it stays the one for the day whatever its title becomes. Only
     *  my own counts, somebody else's in a shared folder does not. */
    fun dayNote(notes: List<SyncObject>, day: LocalDate, userId: Int): SyncObject? = notes
        .filter { it.data.optString("day") == day.toString() && !it.data.has("trashed") && it.owner == userId }
        .minByOrNull { it.data.optDouble("created", 0.0) }

    /** The same id on all my devices: two that start the day without a connection end up with one note. */
    fun dayId(day: LocalDate, userId: Int) = "day-$userId-$day"

    /** The notes that link to [noteId] with ">>", newest first (a4cbb82d). Locked notes and ones in the trash say nothing. */
    fun linkedFrom(notes: List<SyncObject>, noteId: String): List<SyncObject> = notes.filter { note ->
        note.id != noteId && !note.data.has("trashed") && !isLocked(note) && blocks(note).let { body ->
            (0 until body.length()).any { index ->
                val spans = body.optJSONObject(index)?.optJSONArray("s") ?: return@any false
                (0 until spans.length()).any { linkTarget(spans.optJSONArray(it)?.optString(2).orEmpty()) == noteId }
            }
        }
    }.sortedByDescending { modified(it) }

    // --- tables (like Apple's): {"t": "table", "r": [["A", "B"], ["C", "D"]], "x": "A | B\nC | D"} ---
    // "x" is the same as plain text for search, previews and older versions. Same as Ubuntu's model.py.

    /** The cells as a rectangle of strings (missing cells filled in, at least 1×1). */
    fun tableRows(block: JSONObject): List<List<String>> {
        val array = block.optJSONArray("r") ?: JSONArray()
        val rows = (0 until array.length()).mapNotNull { index -> array.optJSONArray(index)?.let { row -> (0 until row.length()).map { row.optString(it) } } }
        val width = rows.maxOfOrNull { it.size }?.takeIf { it > 0 } ?: 1
        return rows.map { it + List(width - it.size) { "" } }.ifEmpty { listOf(listOf("")) }
    }

    fun tableText(rows: List<List<String>>) = rows.joinToString("\n") { it.joinToString(" | ") }

    fun tableBlock(rows: List<List<String>>): JSONObject {
        val clean = tableRows(JSONObject().put("r", JSONArray(rows.map { JSONArray(it) })))
        return JSONObject().put("t", "table").put("r", JSONArray(clean.map { JSONArray(it) })).put("x", tableText(clean))
    }

    fun newTable(columns: Int = 3, rows: Int = 3) = tableBlock(List(rows) { List(columns) { "" } })

    /** Nothing typed, no picture, file or divider (whitespace does not count). */
    fun isEmptyBody(blocks: JSONArray): Boolean = (0 until blocks.length()).all { index ->
        val block = blocks.optJSONObject(index) ?: return@all true
        block.optString("t", "body") !in setOf("image", "file", "divider", "table") && block.optString("x").isBlank()
    }

    /** One comparable string per block (text, or the kind and file for images and files). */
    fun blockLines(blocks: JSONArray): List<String> = (0 until blocks.length()).map { index ->
        val block = blocks.optJSONObject(index) ?: JSONObject()
        "${block.optString("t")}:${block.optString("x")}${block.optString("f")}"
    }

    /** Indices in [new] of lines that are new or changed compared to [old] (longest common
     *  subsequence, like a diff). Mirrors model.changed_lines on Ubuntu. */
    fun changedLines(old: List<String>, new: List<String>): List<Int> {
        val n = old.size
        val m = new.size
        val length = Array(n + 1) { IntArray(m + 1) }
        for (i in n - 1 downTo 0) for (j in m - 1 downTo 0) {
            length[i][j] = if (old[i] == new[j]) length[i + 1][j + 1] + 1 else maxOf(length[i + 1][j], length[i][j + 1])
        }
        val kept = mutableSetOf<Int>()
        var i = 0
        var j = 0
        while (i < n && j < m) {
            when {
                old[i] == new[j] -> { kept.add(j); i++; j++ }
                length[i + 1][j] >= length[i][j + 1] -> i++
                else -> j++
            }
        }
        return (0 until m).filter { it !in kept }
    }

    fun modified(obj: SyncObject): Double = obj.data.optDouble("modified", obj.updated).let { if (it.isNaN()) obj.updated else it }

    private val months = listOf(tr("Januar"), tr("Februar"), tr("März"), tr("April"), tr("Mai"), tr("Juni"), tr("Juli"), tr("August"),
        tr("September"), tr("Oktober"), tr("November"), tr("Dezember"))
    private val weekdays = listOf(tr("Montag"), tr("Dienstag"), tr("Mittwoch"), tr("Donnerstag"), tr("Freitag"), tr("Samstag"), tr("Sonntag"))

    private fun date(seconds: Double): LocalDate =
        Instant.ofEpochMilli((seconds * 1000).toLong()).atZone(ZoneId.systemDefault()).toLocalDate()

    fun created(obj: SyncObject): Double = obj.data.optDouble("created", Double.NaN).let { if (it.isNaN()) modified(obj) else it }

    val NOTE_SORTS = listOf("modified" to tr("Bearbeitungsdatum"), "created" to tr("Erstellungsdatum"), "title" to tr("Titel"))

    /** How a board shows its cards (2df5d14f): its field "sort", missing means their own order. That order is never touched. Same as Ubuntu's model.py. */
    val CARD_SORTS = listOf("" to tr("Eigene Reihenfolge"), "priority" to tr("Nach Priorität sortieren"), "due" to tr("Nach Fälligkeit sortieren"))

    fun sortCards(cards: List<SyncObject>, sort: String): List<SyncObject> {
        val own = cards.sortedBy { it.data.optDouble("order", 0.0) }
        return when (sort) {
            "priority" -> own.sortedBy { listOf("hoch", "mittel", "niedrig").indexOf(it.data.optString("priority")).let { at -> if (at < 0) 3 else at } }
            "due" -> own.sortedBy { card -> card.data.optString("due").takeIf { runCatching { LocalDate.parse(it) }.isSuccess } ?: "9999-99-99" }
            else -> own
        }
    }

    class Sorted(val note: SyncObject, val group: String, val stamp: Double)

    /** Like Apple (and linux/linotes/model.py sort_notes): pinned first, then edit date,
     *  creation date (newest first, grouped by day) or title (A–Z, no date groups). */
    fun sortNotes(notes: List<SyncObject>, order: String, pinnedFirst: Boolean = true): List<Sorted> {
        val stamp: (SyncObject) -> Double = if (order == "created") ::created else ::modified
        val pinned = if (pinnedFirst) notes.filter { it.data.optBoolean("pinned") && !it.data.has("trashed") } else emptyList()
        val others = notes - pinned.toSet()
        fun arrange(part: List<SyncObject>) =
            if (order == "title") part.sortedBy { title(it).lowercase() } else part.sortedByDescending(stamp)
        return arrange(pinned).map { Sorted(it, tr("Angeheftet"), stamp(it)) } + arrange(others).map {
            Sorted(it, if (order == "title") (if (pinned.isNotEmpty()) tr("Notizen") else "") else dateGroup(stamp(it)), stamp(it))
        }
    }

    fun dateGroup(seconds: Double): String {
        val today = LocalDate.now()
        val day = date(seconds)
        val delta = ChronoUnit.DAYS.between(day, today)
        return when {
            delta <= 0 -> tr("Heute")
            delta == 1L -> tr("Gestern")
            delta < 7 -> tr("Vorherige 7 Tage")
            delta < 30 -> tr("Vorherige 30 Tage")
            day.year == today.year -> months[day.monthValue - 1]
            else -> "${months[day.monthValue - 1]} ${day.year}"
        }
    }

    fun shortDate(seconds: Double): String {
        val moment = Instant.ofEpochMilli((seconds * 1000).toLong()).atZone(ZoneId.systemDefault())
        val delta = ChronoUnit.DAYS.between(moment.toLocalDate(), LocalDate.now())
        return when {
            delta <= 0 -> moment.format(DateTimeFormatter.ofPattern("HH:mm"))
            delta == 1L -> tr("Gestern")
            delta < 7 -> weekdays[moment.dayOfWeek.value - 1]
            else -> Dates.compact(moment.toLocalDate())
        }
    }

    fun longDate(seconds: Double): String {
        val moment = Instant.ofEpochMilli((seconds * 1000).toLong()).atZone(ZoneId.systemDefault())
        return tr("{dayOfMonth}. {value} {year} um {value2}", "dayOfMonth" to moment.dayOfMonth, "value" to (months[moment.monthValue - 1]), "year" to moment.year, "value2" to (moment.format(DateTimeFormatter.ofPattern("HH:mm"))))
    }

    fun now() = System.currentTimeMillis() / 1000.0

    // --- defaults (same stable ids as on Linux; everything starts private) ---

    fun privateFolder(userId: Int) = "notes-$userId"
    fun defaultList(userId: Int) = "list-$userId"
    fun defaultBoard(userId: Int) = "board-$userId"
    val defaultColumns = listOf("offen" to tr("Offen"), "arbeit" to tr("In Arbeit"), "fertig" to tr("Erledigt"))

    fun ensureDefaults(sync: SyncEngine) {
        val userId = sync.userId
        if (userId == 0) return
        if (!sync.exists(privateFolder(userId)))
            sync.put("folder", JSONObject().put("name", tr("Notizen")).put("order", 0), null, privateFolder(userId))
        if (!sync.exists(defaultList(userId)))
            sync.put("list", JSONObject().put("name", tr("Einkaufsliste")).put("grocery", true).put("order", 0), null, defaultList(userId))
        val board = defaultBoard(userId)
        if (!sync.exists(board)) {
            sync.put("board", JSONObject().put("name", tr("Aufgaben")).put("order", 0), null, board)
            defaultColumns.forEachIndexed { order, (key, name) ->
                sync.put("column", JSONObject().put("board", board).put("name", name).put("order", order), null, "$board-$key")
            }
        }
    }

    // --- groceries -------------------------------------------------

    private val groceries = listOf(
        "Obst & Gemüse" to listOf("apfel", "äpfel", "banane", "birne", "orange", "zitrone", "limette", "traube", "beere",
            "erdbeer", "himbeer", "heidelbeer", "kirsche", "pfirsich", "nektarine", "mango", "ananas", "kiwi", "melone",
            "pflaume", "tomate", "gurke", "salat", "paprika", "zwiebel", "knoblauch", "kartoffel", "möhre", "karotte",
            "zucchini", "aubergine", "brokkoli", "blumenkohl", "kohl", "spinat", "lauch", "porree", "sellerie", "pilz",
            "champignon", "avocado", "ingwer", "petersilie", "schnittlauch", "basilikum", "radieschen", "rucola", "mais",
            "kürbis", "obst", "gemüse", "kräuter", "fenchel", "spargel", "rote bete"),
        "Brot & Backwaren" to listOf("brot", "brötchen", "toast", "baguette", "croissant", "brezel", "kuchen", "zwieback",
            "knäcke", "semmel", "laugen", "wrap", "tortilla"),
        "Milchprodukte & Eier" to listOf("milch", "butter", "käse", "joghurt", "quark", "sahne", "schmand", "creme fraiche",
            "crème fraîche", "frischkäse", "mozzarella", "parmesan", "feta", "ei", "eier", "margarine", "kefir", "buttermilch",
            "skyr", "gouda"),
        "Fleisch & Fisch" to listOf("fleisch", "hähnchen", "huhn", "pute", "rind", "schwein", "hack", "wurst", "schinken",
            "salami", "speck", "bacon", "würstchen", "fisch", "lachs", "thunfisch", "garnele", "aufschnitt", "steak",
            "schnitzel", "leberwurst"),
        "Tiefkühl" to listOf("tk", "tiefkühl", "eis", "speiseeis", "vanilleeis", "schokoeis", "eiscreme", "eis am stiel",
            "pizza", "pommes", "fischstäbchen", "gefroren"),
        "Vorrat" to listOf("nudel", "spaghetti", "reis", "mehl", "zucker", "salz", "öl", "essig", "linsen", "bohnen",
            "kichererbsen", "dose", "konserve", "müsli", "haferflocken", "cornflakes", "honig", "marmelade", "nutella",
            "erdnussbutter", "backpulver", "hefe", "brühe", "tomatenmark", "passierte", "polenta", "couscous", "quinoa",
            "olivenöl", "rapsöl", "sonnenblumenöl"),
        "Gewürze & Soßen" to listOf("pfeffer", "gewürz", "paprikapulver", "curry", "ketchup", "senf", "mayo", "soße",
            "sauce", "sojasauce", "zimt", "oregano", "chili", "vanille"),
        "Getränke" to listOf("wasser", "saft", "cola", "limo", "bier", "wein", "sekt", "kaffee", "tee", "sprudel",
            "schorle", "kakao", "energy", "eistee", "milchshake"),
        "Süßes & Snacks" to listOf("schokolade", "chips", "keks", "gummibär", "bonbon", "nüsse", "nuss", "cracker",
            "riegel", "popcorn", "salzstangen", "süßigkeit"),
        "Drogerie" to listOf("zahnpasta", "zahnbürste", "shampoo", "duschgel", "seife", "deo", "creme", "rasier",
            "taschentuch", "toilettenpapier", "klopapier", "watte", "pflaster", "tampon", "binde", "windel",
            "sonnencreme", "spülung"),
        "Haushalt" to listOf("spülmittel", "waschmittel", "müllbeutel", "müllsack", "küchenrolle", "schwamm", "reiniger",
            "alufolie", "frischhaltefolie", "backpapier", "batterie", "glühbirne", "spültabs", "tabs", "weichspüler",
            "kerze", "servietten"),
        "Tierbedarf" to listOf("katzenfutter", "hundefutter", "futter", "katzenstreu", "leckerli"),
    )

    /** The same aisles for English and French lists (keys stay German) – generated from Ubuntu's model.GROCERY_WORDS;
     *  only the app language's words count ("pommes" are apples in French, chips in German). */
    val groceryWords: Map<String, Map<String, List<String>>> = mapOf(
        "en" to mapOf(
            "Obst & Gemüse" to listOf("apple", "banana", "pear", "orange", "lemon", "lime", "grape", "berry", "berries", "strawberr", "raspberr", "blueberr", "cherr", "peach", "nectarine", "mango", "pineapple", "kiwi", "melon", "plum", "tomato", "cucumber", "lettuce", "salad", "pepper", "onion", "garlic", "potato", "carrot", "courgette", "zucchini", "aubergine", "eggplant", "broccoli", "cauliflower", "cabbage", "spinach", "leek", "celery", "mushroom", "avocado", "ginger", "parsley", "chives", "basil", "radish", "rocket", "arugula", "sweetcorn", "corn", "pumpkin", "fruit", "veg", "herbs", "fennel", "asparagus", "beetroot"),
            "Brot & Backwaren" to listOf("bread", "roll", "toast", "baguette", "croissant", "pretzel", "cake", "bagel", "muffin", "crispbread", "wrap", "tortilla", "loaf", "wholemeal"),
            "Milchprodukte & Eier" to listOf("milk", "butter", "cheese", "yoghurt", "yogurt", "quark", "cream", "creme fraiche", "crème fraîche", "cream cheese", "mozzarella", "parmesan", "feta", "egg", "eggs", "margarine", "kefir", "buttermilk", "skyr", "cheddar"),
            "Fleisch & Fisch" to listOf("meat", "chicken", "turkey", "beef", "pork", "mince", "sausage", "ham", "salami", "bacon", "fish", "salmon", "tuna", "prawn", "shrimp", "cold cuts", "steak", "lamb"),
            "Tiefkühl" to listOf("frozen", "ice cream", "ice lolly", "pizza", "chips", "fries", "fish fingers", "peas"),
            "Vorrat" to listOf("pasta", "spaghetti", "noodle", "rice", "flour", "sugar", "salt", "oil", "vinegar", "lentil", "beans", "chickpea", "tin", "can", "cereal", "muesli", "oats", "porridge", "cornflakes", "honey", "jam", "peanut butter", "baking powder", "yeast", "stock", "tomato paste", "passata", "couscous", "quinoa", "olive oil"),
            "Gewürze & Soßen" to listOf("spice", "paprika", "curry", "ketchup", "mustard", "mayo", "sauce", "soy sauce", "cinnamon", "oregano", "chilli", "chili", "vanilla", "seasoning"),
            "Getränke" to listOf("water", "juice", "cola", "lemonade", "beer", "wine", "prosecco", "coffee", "tea", "sparkling", "cocoa", "energy drink", "iced tea", "smoothie", "squash"),
            "Süßes & Snacks" to listOf("chocolate", "crisps", "biscuit", "cookie", "sweets", "candy", "nuts", "cracker", "bar", "popcorn", "pretzels", "snack"),
            "Drogerie" to listOf("toothpaste", "toothbrush", "shampoo", "shower gel", "soap", "deodorant", "lotion", "razor", "tissues", "toilet paper", "toilet roll", "cotton", "plaster", "tampon", "pad", "nappies", "diaper", "sunscreen", "conditioner"),
            "Haushalt" to listOf("washing-up liquid", "dish soap", "detergent", "laundry", "bin bag", "trash bag", "kitchen roll", "paper towel", "sponge", "cleaner", "foil", "cling film", "baking paper", "battery", "batteries", "light bulb", "dishwasher", "tablets", "fabric softener", "candle", "napkins"),
            "Tierbedarf" to listOf("cat food", "dog food", "pet food", "cat litter", "treats")),
        "fr" to mapOf(
            "Obst & Gemüse" to listOf("pomme", "banane", "poire", "orange", "citron", "raisin", "fraise", "framboise", "myrtille", "cerise", "pêche", "nectarine", "mangue", "ananas", "kiwi", "melon", "prune", "tomate", "concombre", "salade", "laitue", "poivron", "oignon", "ail", "carotte", "courgette", "aubergine", "brocoli", "chou", "épinard", "poireau", "céleri", "champignon", "avocat", "gingembre", "persil", "ciboulette", "basilic", "radis", "roquette", "maïs", "potiron", "citrouille", "fruit", "légume", "herbes", "fenouil", "asperge", "betterave", "pomme de terre"),
            "Brot & Backwaren" to listOf("pain", "baguette", "croissant", "brioche", "gâteau", "biscotte", "tortilla", "viennoiserie", "pain de mie"),
            "Milchprodukte & Eier" to listOf("lait", "beurre", "fromage", "yaourt", "crème", "crème fraîche", "mozzarella", "parmesan", "feta", "œuf", "oeuf", "œufs", "oeufs", "margarine", "kéfir", "comté", "emmental", "camembert"),
            "Fleisch & Fisch" to listOf("viande", "poulet", "dinde", "bœuf", "boeuf", "porc", "haché", "saucisse", "jambon", "saucisson", "lardons", "bacon", "poisson", "saumon", "thon", "crevette", "steak", "agneau", "charcuterie"),
            "Tiefkühl" to listOf("surgelé", "glace", "pizza", "frites", "bâtonnets de poisson", "congelé"),
            "Vorrat" to listOf("pâtes", "spaghetti", "riz", "farine", "sucre", "sel", "huile", "vinaigre", "lentilles", "haricots", "pois chiches", "conserve", "boîte", "céréales", "muesli", "flocons d'avoine", "miel", "confiture", "levure", "bouillon", "concentré de tomate", "coulis", "semoule", "couscous", "quinoa", "huile d'olive"),
            "Gewürze & Soßen" to listOf("poivre", "épice", "paprika", "curry", "ketchup", "moutarde", "mayonnaise", "sauce", "sauce soja", "cannelle", "origan", "piment", "vanille"),
            "Getränke" to listOf("eau", "jus", "cola", "limonade", "bière", "vin", "champagne", "café", "thé", "eau gazeuse", "cacao", "sirop", "thé glacé"),
            "Süßes & Snacks" to listOf("chocolat", "chips", "biscuit", "gâteaux secs", "bonbon", "noix", "noisettes", "cacahuètes", "crackers", "barre", "pop-corn", "bretzels"),
            "Drogerie" to listOf("dentifrice", "brosse à dents", "shampooing", "gel douche", "savon", "déodorant", "crème", "rasoir", "mouchoirs", "papier toilette", "coton", "pansement", "tampon", "serviettes hygiéniques", "couches", "crème solaire", "après-shampooing"),
            "Haushalt" to listOf("liquide vaisselle", "lessive", "sacs poubelle", "essuie-tout", "éponge", "nettoyant", "papier alu", "film alimentaire", "papier cuisson", "pile", "piles", "ampoule", "lave-vaisselle", "tablettes", "adoucissant", "bougie", "serviettes"),
            "Tierbedarf" to listOf("croquettes", "pâtée", "litière", "friandises")))

    const val OTHER = "Sonstiges"
    val categoryOrder = groceries.map { it.first } + OTHER

    fun groceryCategory(text: String): String {
        val lowered = " ${text.lowercase()} "
        var best: Pair<String, Int>? = null
        val wordsFor = groceryWords[I18n.language()]
        for ((name, german) in groceries) {
            for (word in wordsFor?.get(name) ?: if (wordsFor != null) emptyList() else german) {
                val found = if (word.length <= 3) {
                    Regex("(?<![\\p{L}\\p{N}])" + Regex.escape(word) + "(?![\\p{L}\\p{N}])").containsMatchIn(lowered)
                } else {
                    lowered.contains(word)
                }
                if (found && (best == null || word.length > best.second)) best = name to word.length
            }
        }
        return best?.first ?: OTHER
    }
}

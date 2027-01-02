package io.github.veritasx1.linotes.data

import org.json.JSONArray
import org.json.JSONObject

/** Bookmarks (card 8e7f3e21): notes, headings and searches a person wants at hand. They are kept in the settings of the
 *  account (list "marks"), encrypted and only for this person. The same rules as on Ubuntu, see shared/lesezeichen/faelle.json. */
object Marks {
    fun note(id: String): JSONObject = JSONObject().put("k", "note").put("n", id)
    fun heading(id: String, text: String): JSONObject = JSONObject().put("k", "heading").put("n", id).put("x", text.trim())
    fun search(query: String, view: String): JSONObject = JSONObject().put("k", "search").put("q", query.trim()).put("in", view)

    fun of(settings: JSONObject): List<JSONObject> = settings.optJSONArray("marks")?.let { list -> (0 until list.length()).mapNotNull { list.optJSONObject(it) } } ?: emptyList()

    private val FIELDS = listOf("k", "n", "x", "q", "in")
    fun same(a: JSONObject, b: JSONObject) = FIELDS.all { a.optString(it) == b.optString(it) }

    fun toggle(marks: List<JSONObject>, mark: JSONObject) = if (marks.any { same(it, mark) }) marks.filterNot { same(it, mark) } else marks + mark

    /** One place up (-1) or down (1) among the bookmarks to be seen; those that cannot be seen now keep their place. */
    fun move(marks: List<JSONObject>, mark: JSONObject, by: Int, seen: (JSONObject) -> Boolean): List<JSONObject> {
        val from = marks.indexOfFirst { same(it, mark) }
        if (from < 0) return marks
        var to = from + by
        while (to in marks.indices && !seen(marks[to])) to += by
        if (to !in marks.indices) return marks
        return marks.toMutableList().also { it.add(to, it.removeAt(from)) }
    }

    /** Can this bookmark be used now? [note] gives the data of a note. A kind of a later version is kept but not shown. */
    fun usable(mark: JSONObject, note: (String) -> JSONObject?): Boolean = when (mark.optString("k")) {
        "note" -> note(mark.optString("n"))?.has("trashed") == false
        // The headings of a locked note are part of what is locked.
        "heading" -> note(mark.optString("n"))?.let { !it.has("trashed") && !it.has("enc") } == true
        "search" -> mark.optString("q").isNotBlank()
        else -> false
    }

    /** A note was locked: the text of its headings must not stay in the settings. */
    fun locked(marks: List<JSONObject>, id: String) = marks.filterNot { it.optString("k") == "heading" && it.optString("n") == id }

    /** A note was deleted for good (not only put into the trash): nothing of it stays in the settings. */
    fun deleted(marks: List<JSONObject>, id: String) = marks.filterNot { it.optString("k") in listOf("note", "heading") && it.optString("n") == id }

    /** The settings with these bookmarks; without any the list goes. */
    fun into(settings: JSONObject, marks: List<JSONObject>) { if (marks.isEmpty()) settings.remove("marks") else settings.put("marks", JSONArray(marks)) }
}

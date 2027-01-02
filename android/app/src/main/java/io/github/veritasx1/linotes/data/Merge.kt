package io.github.veritasx1.linotes.data

import org.json.JSONArray
import org.json.JSONObject

/** Two versions of one object, changed at the same time from the same starting point: put them together so that nobody's text is lost
 *  (card bb77f3d7). Pure data, no network. Twin of linux/linotes/merge.py – shared/konflikte/faelle.json holds the cases both must pass. */
object Merge {
    /** [copy]: something could not be combined. [data] then holds THEIR version of it, and the caller keeps MINE as a second object. */
    class Result(val data: JSONObject, val copy: Boolean)

    private object Missing
    /** Longer texts, combined line by line. If the same lines were changed on both sides, both versions stay in the text. */
    private val LONG_TEXTS = setOf("notes", "impact", "verification")
    /** One-line texts: "theirs / mine". */
    private val SHORT_TEXTS = setOf("title", "name", "text")
    /** The later time counts. */
    private val TIMES = setOf("modified")
    /** A plan's table only makes sense as a whole once rows or columns were added, removed or renamed. */
    private val TABLE = listOf("mode", "cols", "rows", "cells")
    /** Fields that belong together: changed on both sides, mine count together. */
    private val TOGETHER = mapOf("card" to listOf("column", "done_at"), "item" to listOf("done", "done_by"))

    /** [base]: what both started from, null if unknown. [marker]: the word that marks a second version in a text. */
    fun merge(kind: String, base: JSONObject?, mine: JSONObject, theirs: JSONObject, marker: String): Result {
        val (data, copy) = merge(kind, base?.let { map(it) }.orEmpty(), map(mine), map(theirs), marker)
        return Result(json(data) as JSONObject, copy)
    }

    /** The same content gives the same text, whatever the order of the keys. */
    fun canonical(value: Any?): String = write(plain(value))

    /** An editor writes a block a little differently from how it was stored. Whatever was not touched – [typed] as it was [shown] – goes
     *  back to its [original] form, or it would count as changed. */
    fun untouched(original: JSONArray, shown: List<JSONObject>, typed: List<JSONObject>): JSONArray {
        if (original.length() != shown.size) return JSONArray(typed)
        val at = HashMap<String, ArrayDeque<Int>>()
        shown.forEachIndexed { index, block -> at.getOrPut(canonical(block)) { ArrayDeque() }.add(index) }
        return JSONArray(typed.map { block -> at[canonical(block)]?.removeFirstOrNull()?.let { original.get(it) } ?: block })
    }

    fun same(a: JSONObject, b: JSONObject) = map(a) == map(b)

    private fun merge(kind: String, base: Map<String, Any?>, mine: Map<String, Any?>, theirs: Map<String, Any?>, marker: String): Pair<Map<String, Any?>, Boolean> {
        val group = when (kind) { "note" -> listOf("body", "enc"); "plan" -> TABLE; else -> emptyList() }
        val result = LinkedHashMap<String, Any?>()
        var copy = false
        for (key in theirs.keys + mine.keys) {
            if (key in group) continue
            val (value, open) = value(key, base.part(key), mine.part(key), theirs.part(key), marker)
            copy = copy || open
            if (value !== Missing) result[key] = value
        }
        TOGETHER[kind]?.let { fields ->
            val before = base.pick(fields); val own = mine.pick(fields); val other = theirs.pick(fields)
            fields.forEach { result.remove(it) }
            result.putAll(if (own == before || own == other) other else own)
        }
        if (group.isNotEmpty()) {
            val (part, open) = group(kind, base.pick(group), mine.pick(group), theirs.pick(group))
            result.putAll(part)
            copy = copy || open
            if (kind == "note") {
                // A locked note's title belongs to its content.
                val source = if (part == mine.pick(group) && part != theirs.pick(group)) mine else theirs
                result.remove("title")
                if ("title" in source) result["title"] = source["title"]
            }
        }
        return result to copy
    }

    private fun group(kind: String, before: Map<String, Any?>, own: Map<String, Any?>, other: Map<String, Any?>): Pair<Map<String, Any?>, Boolean> {
        if (own == other || own == before) return other to false
        if (other == before) return own to false
        if (kind == "note") {
            if (listOf(before, own, other).all { it.keys == setOf("body") && it["body"] is List<*> })
                list(before["body"] as List<*>, own["body"] as List<*>, other["body"] as List<*>)?.let { return mapOf("body" to it) to false }
            return other to true
        }
        // Plan: only cells changed, the table itself is the same everywhere – cell by cell.
        if (before.isNotEmpty() && listOf(own, other).all { it - "cells" == before - "cells" })
            cells(before["cells"], own["cells"], other["cells"])?.let { return (other + ("cells" to it)) to false }
        return other to true
    }

    private fun cells(base: Any?, mine: Any?, theirs: Any?): List<Any?>? {
        if (base !is List<*> || mine !is List<*> || theirs !is List<*> || base.size != mine.size || base.size != theirs.size) return null
        return base.indices.map { at ->
            when {
                mine[at] == base[at] || mine[at] == theirs[at] -> theirs[at]
                theirs[at] == base[at] -> mine[at]
                else -> cells(base[at], mine[at], theirs[at]) ?: return null
            }
        }
    }

    private fun value(key: String, before: Any?, own: Any?, other: Any?, marker: String): Pair<Any?, Boolean> {
        if (own == other || own == before) return other to false
        if (other == before) return own to false
        if (key in TIMES && own is Number && other is Number) return (if (own.toDouble() >= other.toDouble()) own else other) to false
        if (own is String && other is String) {
            if (key in LONG_TEXTS) return text(before as? String ?: "", own, other, marker) to false
            if (key in SHORT_TEXTS) return short(own, other) to false
        }
        // One side emptied the text, the other wrote on: the written one stays.
        if (key in LONG_TEXTS || key in SHORT_TEXTS) return (if (own is String) own else other) to false
        if (own is Map<*, *> && other is Map<*, *>) {
            val result = LinkedHashMap<String, Any?>()
            var copy = false
            for (inner in (other.keys + own.keys).map { it as String }) {
                val (value, open) = value(inner, (before as? Map<*, *>).orEmpty().part(inner), own.part(inner), other.part(inner), marker)
                copy = copy || open
                if (value !== Missing) result[inner] = value
            }
            return result to copy
        }
        if (own is List<*> && other is List<*>) {
            val origin = before as? List<*> ?: emptyList<Any?>()
            if (key == "history") {
                val entries = entries(origin, own, other)
                return (if (entries.all { it is Map<*, *> }) entries.sortedBy { ((it as Map<*, *>)["at"] as? Number)?.toDouble() ?: 0.0 } else entries) to false
            }
            if (key == "files" || key == "evidence" || key == "aliases" || key == "marks") return entries(origin, own, other) to false
            return list(origin, own, other)?.let { it to false } ?: (other to true)
        }
        return own to false     // a single value (color, due date, order, person …): the later one counts, as before
    }

    /** The one stretch in which two lists differ: from, to (in base) and the new content. */
    private fun hunk(base: List<*>, new: List<*>): Triple<Int, Int, List<*>> {
        var start = 0
        while (start < base.size && start < new.size && base[start] == new[start]) start++
        var tail = 0
        while (tail < base.size - start && tail < new.size - start && base[base.size - 1 - tail] == new[new.size - 1 - tail]) tail++
        return Triple(start, base.size - tail, new.subList(start, new.size - tail))
    }

    /** Lists whose changes do not touch each other, or null. Added at the same place: theirs, then mine. */
    private fun list(base: List<*>, mine: List<*>, theirs: List<*>): List<Any?>? {
        if (mine == theirs || mine == base) return theirs
        if (theirs == base) return mine
        if (base.size == mine.size && base.size == theirs.size) return base.indices.map { at ->
            when {
                mine[at] == base[at] || mine[at] == theirs[at] -> theirs[at]
                theirs[at] == base[at] -> mine[at]
                else -> return null
            }
        }
        val (mStart, mEnd, mNew) = hunk(base, mine)
        val (tStart, tEnd, tNew) = hunk(base, theirs)
        if (tEnd <= mStart) return base.subList(0, tStart) + tNew + base.subList(tEnd, mStart) + mNew + base.subList(mEnd, base.size)
        if (mEnd <= tStart) return base.subList(0, mStart) + mNew + base.subList(mEnd, tStart) + tNew + base.subList(tEnd, base.size)
        return null
    }

    private fun text(base: String, mine: String, theirs: String, marker: String): String {
        if (base.isNotEmpty()) list(base.split("\n"), mine.split("\n"), theirs.split("\n"))?.let { return it.joinToString("\n") }
        if (mine in theirs) return theirs
        if (theirs in mine) return mine
        return "$theirs\n\n$marker\n$mine"
    }

    private fun short(mine: String, theirs: String) = if (mine in theirs) theirs else if (theirs in mine) mine else "$theirs / $mine"

    /** Files are known by their reference, everything else by its whole content. */
    private fun identity(entry: Any?): String {
        val file = (entry as? Map<*, *>)?.get("f")
        return if (file != null && file != "") "f:$file" else write(entry)
    }

    /** Lists used as collections (files, evidence, history): additions of both, removals of both. */
    private fun entries(base: List<*>, mine: List<*>, theirs: List<*>): List<Any?> {
        val before = base.associateBy { identity(it) }; val own = mine.associateBy { identity(it) }; val other = theirs.associateBy { identity(it) }
        val result = ArrayList<Any?>()
        for ((key, entry) in other) {
            if (key in before && key !in own) continue      // removed here
            result.add(if (key in own && own[key] != before[key]) own[key] else entry)
        }
        for ((key, entry) in own) if (key !in before && key !in other) result.add(entry)
        return result
    }

    // --- JSON as plain Kotlin values, which compare by content ---

    private fun Map<*, *>.part(key: String): Any? = if (containsKey(key)) this[key] else Missing
    private fun Map<String, Any?>.pick(keys: List<String>) = keys.filter { containsKey(it) }.associateWith { this[it] }
    @Suppress("UNCHECKED_CAST")
    private fun map(json: JSONObject) = plain(json) as Map<String, Any?>

    private fun plain(value: Any?): Any? = when (value) {
        null, JSONObject.NULL -> null
        is JSONObject -> value.keys().asSequence().associateWith { plain(value.get(it)) }
        is JSONArray -> (0 until value.length()).map { plain(value.get(it)) }
        is Int -> value.toLong()
        // 1 and 1.0 are the same number, whichever app wrote it
        is Float, is Double -> (value as Number).toDouble().let { if (it % 1.0 == 0.0 && Math.abs(it) < 1e15) it.toLong() else it }
        else -> value
    }

    private fun json(value: Any?): Any = when (value) {
        null -> JSONObject.NULL
        is Map<*, *> -> JSONObject().also { for ((key, inner) in value) it.put(key as String, json(inner)) }
        is List<*> -> JSONArray().also { for (inner in value) it.put(json(inner)) }
        else -> value
    }

    private fun write(value: Any?): String = when (value) {
        is Map<*, *> -> value.entries.sortedBy { it.key as String }.joinToString(",", "{", "}") { JSONObject.quote(it.key as String) + ":" + write(it.value) }
        is List<*> -> value.joinToString(",", "[", "]") { write(it) }
        is String -> JSONObject.quote(value)
        else -> value.toString()
    }
}

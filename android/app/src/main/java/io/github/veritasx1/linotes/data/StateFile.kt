package io.github.veritasx1.linotes.data

import org.json.JSONObject
import java.io.BufferedWriter
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/** The one file everything is kept in, with the version before it (card a8302e6f: a damaged file was silently thrown away, and with it what was
 *  not on the server yet). Whatever cannot be read is put aside, never overwritten. Twin of the same rule in linux/linotes. */
class StateFile(private val folder: File, private val name: String = "state-v2") {
    enum class Found { NOTHING, GOOD, OLDER, DAMAGED }

    private val file = File(folder, "$name.json")
    private val before = File(folder, "$name.vorige.json")
    private val new = File(folder, "$name.tmp")

    /** What was put aside, oldest first. */
    val damaged: List<File> get() = folder.listFiles { f -> f.name.startsWith("$name.beschaedigt-") }.orEmpty().sortedBy { it.name }

    /** [take] reads a version and throws if it cannot. GOOD: the newest one; OLDER: that one was damaged, the version before it is used;
     *  DAMAGED: none of them can be read. */
    fun load(take: (JSONObject) -> Unit): Found {
        fun reads(which: File) = try { take(JSONObject(which.readText())); true } catch (error: Exception) { false }
        val there = file.exists()
        if (there && reads(file)) return Found.GOOD
        if (there) putAside(file)
        // The app was stopped between the two renames of save(): the new version is complete, only its name is missing.
        if (!there && new.exists() && reads(new)) return Found.GOOD
        if (before.exists()) {
            if (reads(before)) return if (there) Found.OLDER else Found.GOOD
            putAside(before)
            return Found.DAMAGED
        }
        return if (there) Found.DAMAGED else Found.NOTHING
    }

    /** Throws when it could not be written (storage full); the version so far stays then. */
    fun save(write: (BufferedWriter) -> Unit) {
        folder.mkdirs()
        FileOutputStream(new).use { stream ->
            val out = stream.bufferedWriter()
            write(out)
            out.flush()
            stream.fd.sync()        // really on the disk before it takes the place of the old one
        }
        if (file.exists() && !file.renameTo(before)) throw IOException("rename")
        if (!new.renameTo(file)) throw IOException("rename")
    }

    /** After signing out nothing stays behind. */
    fun forget() { before.delete(); new.delete(); damaged.forEach { it.delete() } }

    private fun putAside(which: File) {
        var number = 0L
        var target: File
        do target = File(folder, "$name.beschaedigt-${System.currentTimeMillis() + number++}.json") while (target.exists())
        if (!which.renameTo(target)) which.copyTo(target)
    }
}

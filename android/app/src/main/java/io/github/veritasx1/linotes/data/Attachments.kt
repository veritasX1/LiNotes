package io.github.veritasx1.linotes.data

import android.media.MediaDataSource
import android.os.ParcelFileDescriptor
import java.io.File
import java.util.UUID

/** What of pictures, files and recordings is kept on the phone (card 3f968267): encrypted with the key of my account. Readable copies
 *  exist only while something is being looked at, and for other apps something was handed to. Nothing stays after signing out. */
class Attachments(private val cache: File, private val key: () -> ByteArray?) {
    private val sealed = File(cache, "sealed")
    private val open = File(cache, "attachments")       // for the quick look
    private val given = File(cache, "attachments/given") // for other apps
    private val reports = File(cache, "reports")
    private val before = File(cache, "files")           // up to 2.3 everything lay here, readable

    /** Android may clear the cache at any time, so null is nothing unusual. */
    fun get(name: String): ByteArray? {
        if (!isName(name)) return null
        val file = File(sealed, name)
        val old = File(before, name)
        if (!file.exists()) return if (old.isFile) old.readBytes() else null
        return try { E2E.openBytes(key() ?: return null, file.readBytes(), name) } catch (error: E2E.CryptoError) {
            file.delete()       // damaged, or of another account: the server has it
            if (old.isFile) old.readBytes() else null
        }
    }

    fun put(name: String, content: ByteArray) {
        if (!isName(name)) return
        val key = key() ?: return
        sealed.mkdirs()
        // First beside it: a half-written file must not be taken for the whole.
        val new = File(sealed, "$name.${UUID.randomUUID()}.new")
        try {
            new.writeBytes(E2E.sealBytes(key, content, name))
            if (!new.renameTo(File(sealed, name))) new.delete()
        } finally { new.delete() }
    }

    /** What earlier versions left readable is encrypted, not deleted: of some pictures this is the only copy anyone can read (card 8c843b1c). */
    fun sealOld() {
        for (file in before.listFiles().orEmpty()) try {
            val content = file.readBytes()
            put(file.name, content)
            val key = key() ?: return
            if (E2E.openBytes(key, File(sealed, file.name).readBytes(), file.name).contentEquals(content)) file.delete()
        } catch (error: Exception) { /* no room: the next start goes on */ }
        before.delete()
    }

    /** A readable copy under its own name, for the quick look. [close] takes it away again. */
    fun show(name: String, title: String, content: ByteArray): File {
        if (!isName(name)) throw E2E.CryptoError("not a file name")
        return File(File(open, "view-" + name.take(12)).apply { mkdirs() }, titleOf(title)).apply { writeBytes(content) }
    }

    fun close(file: File) {
        val folder = file.parentFile ?: return
        if (folder.parentFile == open && folder.name.startsWith("view-")) folder.deleteRecursively()
    }

    /** Another app may read later (a draft of a mail): it gets a copy of its own. */
    fun give(file: File): File {
        if (!file.startsWith(open) || file.startsWith(given)) return file
        return file.copyTo(File(File(given, UUID.randomUUID().toString()).apply { mkdirs() }, file.name))
    }

    /** At the start: what a crash left behind, and what other apps have had for a day. [keep]: the camera app may still be writing it. */
    fun tidy(now: Long = System.currentTimeMillis(), keep: String? = null) {
        for (folder in listOf("photos", "recordings")) File(cache, folder).listFiles()?.forEach { if (it.name != keep) it.deleteRecursively() }
        open.listFiles()?.forEach { if (it != given) it.deleteRecursively() }
        for (item in listOf(given, reports).flatMap { it.listFiles().orEmpty().toList() }) if (now - item.lastModified() > DAY) item.deleteRecursively()
        sealed.listFiles()?.forEach { if (it.name.endsWith(".new")) it.delete() }
    }

    fun forget() { for (folder in listOf(sealed, before, open, reports, File(cache, "photos"), File(cache, "recordings"))) folder.deleteRecursively() }

    /** For what wants a file: it has no name any more by the time it is read. */
    fun <T> asFile(content: ByteArray, use: (ParcelFileDescriptor) -> T): T {
        val file = File.createTempFile("look", null, open.apply { mkdirs() })
        val descriptor = try {
            file.writeBytes(content)
            ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
        } finally { file.delete() }
        return descriptor.use(use)
    }

    companion object {
        private const val DAY = 24 * 60 * 60 * 1000L

        private val NAME = Regex("[A-Za-z0-9_-]{1,64}")

        /** The names of files come with the note, and of their places on the server. LiNotes itself only ever makes 32 hex digits;
         *  anything else counts as not readable. Ubuntu has the same rule. */
        fun isName(name: String) = NAME.matches(name)

        /** The name a file is shown under: its last part, short enough for the phone. */
        fun titleOf(title: String): String {
            var name = title.substringAfterLast('/').substringAfterLast('\\').filterNot { it.isISOControl() }.trim().trimStart('.')
            while (name.toByteArray().size > 200) name = name.drop(1)
            return name.ifEmpty { io.github.veritasx1.linotes.i18n.tr("Datei") }
        }
    }
}

/** A recording from memory. */
class SoundOf(private val content: ByteArray) : MediaDataSource() {
    override fun getSize() = content.size.toLong()
    override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
        if (position >= content.size) return -1
        val count = minOf(size.toLong(), content.size - position).toInt()
        content.copyInto(buffer, offset, position.toInt(), position.toInt() + count)
        return count
    }
    override fun close() {}
}

package io.github.veritasx1.linotes

import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.Attachments
import io.github.veritasx1.linotes.data.SoundOf
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LookFile
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Card 3f968267: nothing readable of pictures and files stays on the phone. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AttachmentsTest {
    private val context = ApplicationProvider.getApplicationContext<android.content.Context>()
    private val cache = File(context.cacheDir, "probe").apply { deleteRecursively(); mkdirs() }
    private var key: ByteArray? = ByteArray(32) { 7 }
    private val kept = Attachments(cache) { key }
    private val word = "Merkwort Heidelbeere".toByteArray()

    @Before fun keystore() = FakeKeyStore.install()

    private fun readable(folder: File = cache) = folder.walkTopDown().filter { it.isFile && String(it.readBytes(), Charsets.ISO_8859_1).contains("Heidelbeere") }.map { it.name }.toList()

    @Test
    fun keptButNotReadable() {
        kept.put("bild", word)
        assertArrayEquals(word, kept.get("bild"))
        assertEquals(1, File(cache, "sealed").list()!!.size)
        assertEquals(emptyList<String>(), readable())
        // Damaged, or of another account: as if it were not there, so it is fetched again.
        key = ByteArray(32) { 8 }
        assertNull(kept.get("bild"))
        assertNull(kept.get("nie da"))
    }

    @Test
    fun aFileNameIsNeverAPath() {
        val mine = File(context.cacheDir, "eigenes").apply { writeBytes(word) }
        fun all() = context.cacheDir.walkTopDown().map { it.path }.toSortedSet()
        File(cache, "sealed").mkdirs(); File(cache, "attachments").mkdirs()
        val before = all()
        for (name in listOf("../../eigenes", mine.path, "..", ".", "", ".still", "a/b", "a\\b", "a\u0000b", "a\nb", "a\n", "Bild 1.jpg", "Größe", "x".repeat(65))) {
            assertFalse(name, Attachments.isName(name))
            assertNull(name, kept.get(name))
            kept.put(name, "anderes".toByteArray())
            assertTrue(name, runCatching { kept.show(name, "eigenes", "anderes".toByteArray()) }.isFailure)
        }
        assertEquals(before, all())
        assertArrayEquals(word, mine.readBytes())
        for (name in listOf("0f3a9c", "local", "A_b-9", "x".repeat(64))) assertTrue(name, Attachments.isName(name))
    }

    @Test
    fun aTitleIsOnlyALastPart() {
        val folder = kept.show("bild", "Plan.pdf", word).parentFile!!
        for ((title, shown) in listOf("../../Plan.pdf" to "Plan.pdf", "C:\\x\\Plan.pdf" to "Plan.pdf", ".." to "Datei", "" to "Datei", "a/" to "Datei", ".Plan" to "Plan")) {
            val file = kept.show("bild", title, word)
            assertEquals(shown, file.name); assertEquals(folder, file.parentFile)
        }
        assertTrue(kept.show("bild", "ü".repeat(300) + ".pdf", word).name.endsWith("ü.pdf"))
    }

    @Test
    fun aNoteCannotAskForAPath() {
        val sync = SyncEngine(context)
        for (reference in listOf("local:../state.json", "local:/etc/hosts", "../x:bild", "7:../../files/x", "7:", "7:a:b", "..", ""))
            assertTrue(reference, runCatching { sync.fetchFile(reference, null) }.exceptionOrNull() is io.github.veritasx1.linotes.data.E2E.CryptoError)
    }

    @Test
    fun whatLayThereReadableIsEncryptedNotLost() {
        val old = File(cache, "files").apply { mkdirs() }
        File(old, "a").writeBytes(word); File(old, "b").writeBytes(word)
        assertEquals(listOf("a", "b"), readable().sorted())         // the check would find it
        assertArrayEquals(word, kept.get("a"))                       // also before it was its turn
        key = null; kept.sealOld()
        assertEquals(listOf("a", "b"), readable().sorted())         // cannot encrypt: stays, nothing is lost
        key = ByteArray(32) { 7 }
        File(cache, "sealed").mkdirs(); File(cache, "sealed/a").writeBytes(byteArrayOf(1, 2))     // broken off in the middle
        assertArrayEquals(word, kept.get("a"))
        kept.sealOld()
        assertEquals(emptyList<String>(), readable())
        assertFalse(old.exists())
        assertArrayEquals(word, kept.get("a")); assertArrayEquals(word, kept.get("b"))
    }

    @Test
    fun aLookLeavesNothingBehind() {
        val state = AppState(SyncEngine(context))
        val files = state.sync.attachments
        val file = files.show("0123456789abcdef", "Rezept.txt", word)
        state.quickLook = LookFile(file, "text/plain")
        assertArrayEquals(word, file.readBytes())
        val given = files.give(file)                                 // "Teilen …"
        assertEquals("Rezept.txt", given.name)
        state.quickLook = null
        assertFalse(file.exists()); assertArrayEquals(word, given.readBytes())
        files.tidy(); assertTrue(given.exists())
        files.tidy(System.currentTimeMillis() + 25 * 60 * 60 * 1000L); assertFalse(given.exists())
        assertEquals("Heidelbeere", files.asFile(word) { android.os.ParcelFileDescriptor.AutoCloseInputStream(it).readBytes().toString(Charsets.UTF_8).substringAfter(" ") })
        assertEquals(emptyList<String>(), readable(context.cacheDir))
    }

    /** Whatever a file is called inside: its readable copy goes when the look is over, and what other apps were given stays. */
    @Test
    fun anyNameGoesAfterTheLook() {
        val there = kept.give(kept.show("a", "Rest.txt", word))
        for (name in listOf("given", "view-", "0123456789abcdef")) { val file = kept.show(name, "Rezept.txt", word); kept.close(file); assertFalse(name, file.exists()) }
        assertTrue(there.exists())
    }

    @Test
    fun theStartRemovesWhatACrashLeft() {
        for (name in listOf("photos/foto.jpg", "recordings/aufnahme.ogg", "attachments/0123/brief.pdf")) File(cache, name).apply { parentFile!!.mkdirs(); writeBytes(word) }
        val report = File(cache, "reports/Plan.pdf").apply { parentFile!!.mkdirs(); writeBytes(word) }
        kept.tidy()
        assertEquals(listOf(report.name), readable())
    }

    @Test
    fun nothingAfterSigningOut() {
        val sync = SyncEngine(context).apply { startLocal("Erika Mustermann") }
        val reference = sync.uploadFile(word, null)
        sync.attachments.put("bild", word)
        sync.attachments.give(sync.attachments.show("0123456789abcdef", "Rezept.txt", word))
        for (name in listOf("files/alt", "reports/Plan.pdf", "photos/foto.jpg")) File(context.cacheDir, name).apply { parentFile!!.mkdirs(); writeBytes(word) }
        assertArrayEquals(word, sync.fetchFile(reference, null))
        assertTrue(readable(context.cacheDir).isNotEmpty())
        sync.signOut()
        assertEquals(emptyList<String>(), readable(context.cacheDir) + readable(context.filesDir))
        assertFalse(File(context.cacheDir, "sealed").exists())
    }

    /** Without an account because it signed out: gone. Without one because the file is damaged: it may be the only copy left. */
    @Test
    fun damageIsNotSigningOut() {
        fun old() = File(context.cacheDir, "files/alt").apply { parentFile!!.mkdirs(); writeBytes(word) }
        old(); SyncEngine(context)
        assertEquals(emptyList<String>(), readable(context.cacheDir))
        val sync = SyncEngine(context).apply { startLocal("Erika Mustermann") }
        sync.attachments.put("bild", word)
        old()
        for (name in listOf("state-v2.json", "state-v2.vorige.json")) File(context.filesDir, name).writeText("{kaputt")
        val again = SyncEngine(context)
        assertEquals("DAMAGED", again.damage.value)
        assertEquals(listOf("alt"), readable(context.cacheDir))
        assertTrue(File(context.cacheDir, "sealed/bild").exists())
        again.startLocal("Erika Mustermann")
        assertTrue(again.damagedFile!!.exists())
    }

    @Test
    fun soundFromMemory() {
        val sound = SoundOf(byteArrayOf(1, 2, 3, 4, 5))
        val part = ByteArray(4)
        assertEquals(5L, sound.size)
        assertEquals(2, sound.readAt(3, part, 1, 3)); assertArrayEquals(byteArrayOf(0, 4, 5, 0), part)
        assertEquals(-1, sound.readAt(5, part, 0, 4))
    }
}

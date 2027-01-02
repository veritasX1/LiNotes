package io.github.veritasx1.linotes

import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject
import io.github.veritasx1.linotes.i18n.I18n
import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.i18n.trn
import io.github.veritasx1.linotes.ui.AudioNotes
import io.github.veritasx1.linotes.ui.folderLabel
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** One German word, two meanings: one and many are translated apart (card 8bcc397e). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class OneAndManyTest {
    private fun texts(language: String): List<String> {
        I18n.use(language, JSONObject(File("../../linux/linotes/locale/$language.json").readText()))
        return listOf("Ordner", "Gesperrt", "Geteilt").flatMap { listOf(trn(it, it, 1), tr(it)) } + tr("März")
    }

    /** Card 52c6836f: these stayed German in every language. */
    @Test fun sharedFoldersAndRecordings() {
        AudioNotes.recordingName()       // its months are read once, in the language of the other tests
        val sync = SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika") }
        val folder = { share: String? -> SyncObject("o1", "folder", share, 1, JSONObject().put("name", "Reise"), false, 1, 0.0, 1) }
        for ((language, shared, recording) in listOf(Triple("en", "Reise (shared)", "Recording "), Triple("fr", "Reise (partagé)", "Enregistrement "))) {
            texts(language)
            assertEquals(shared, folderLabel(sync, folder("s1")))
            assertEquals("Reise", folderLabel(sync, folder(null)))
            assertTrue(AudioNotes.recordingName(), AudioNotes.recordingName().startsWith(recording))
        }
    }

    private val before = I18n.language()
    private val catalog = I18n.entries()

    @After fun back() = I18n.use(before, catalog)

    @Test fun eachMeaningHasItsWord() {
        assertEquals(listOf("Folder", "Folders", "Locked", "Locked", "Shared", "Shared", "March"), texts("en"))
        assertEquals(listOf("Dossier", "Dossiers", "Verrouillée", "Verrouillées", "Partagé", "Partagés", "mars"), texts("fr"))
    }
}

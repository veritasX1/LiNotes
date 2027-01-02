package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.data.StateFile
import io.github.veritasx1.linotes.data.StateFile.Found
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.io.IOException

/** Card a8302e6f: a damaged file is neither thrown away nor overwritten, and the version before it is opened. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class StateFileTest {
    @get:Rule val folder = TemporaryFolder()
    private val store by lazy { StateFile(folder.root) }
    private val now get() = File(folder.root, "state-v2.json")
    private fun write(n: Int) = store.save { it.write("""{"n":$n}""") }
    private fun read(): Pair<Found, Int> { var n = 0; return store.load { n = it.getInt("n") } to n }

    @Test fun firstStart() = assertEquals(Found.NOTHING to 0, read())

    @Test fun damagedFileGivesTheOneBefore() {
        write(1); write(2)
        assertEquals(Found.GOOD to 2, read())
        now.writeText("""{"n":3,"pend""")
        assertEquals(Found.OLDER to 1, read())
        assertEquals("""{"n":3,"pend""", store.damaged.single().readText())
        write(4)
        assertEquals(Found.GOOD to 4, read())
        assertEquals(1, store.damaged.size)
        store.forget()
        assertEquals(listOf("state-v2.json"), folder.root.list()!!.toList())
    }

    @Test fun nothingLeftToRead() {
        write(1); write(2)
        now.writeText(""); File(folder.root, "state-v2.vorige.json").writeText("x")
        assertEquals(Found.DAMAGED to 0, read())
        assertEquals(2, store.damaged.size)
    }

    @Test fun stoppedBetweenTheTwoRenames() {
        write(1); write(2)
        now.renameTo(File(folder.root, "state-v2.vorige.json"))
        File(folder.root, "state-v2.tmp").writeText("""{"n":3}""")
        assertEquals(Found.GOOD to 3, read())
        File(folder.root, "state-v2.tmp").writeText("""{"n":""")
        assertEquals(Found.GOOD to 2, read())
    }

    @Test fun failedSaveLeavesTheOldOne() {
        write(1)
        assertTrue(runCatching { store.save { it.write("{\"n\""); throw IOException("voll") } }.isFailure)
        assertEquals(Found.GOOD to 1, read())
        assertEquals(1, JSONObject(now.readText()).getInt("n"))
    }
}

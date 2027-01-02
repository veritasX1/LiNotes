package io.github.veritasx1.linotes

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog
import java.io.File

/** Card abe9d2ea: nothing from a note gets into the system's log. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ProtokollTest {
    @Test
    fun theMessageOfAnErrorStaysOut() {
        logged("No link preview", java.net.UnknownHostException("merkwort.example.org"))
        val lines = ShadowLog.getLogsForTag("LiNotes")
        assertEquals(listOf("No link preview: UnknownHostException"), lines.map { it.msg })
        assertTrue(lines.all { it.throwable == null })
    }

    @Test
    fun thereIsNoOtherWay() {
        val sources = File("src/main/java").walkTopDown().filter { it.extension == "kt" }.toList()
        assertTrue(sources.size > 20)
        assertEquals(listOf("Protokoll.kt"), sources.filter { f -> Regex("""\bLog\.(v|d|i|w|e|wtf)\(|printStackTrace|println\(""").containsMatchIn(f.readText()) }.map { it.name })
    }
}

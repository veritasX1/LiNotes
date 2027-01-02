package io.github.veritasx1.linotes

import io.github.veritasx1.linotes.data.Merge
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Card bb77f3d7: the cases both apps must pass (shared/konflikte/faelle.json, twin of linux/tests). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class MergeTest {
    @Test
    fun sharedCases() {
        val cases = JSONObject(File(System.getProperty("linotes.repo")!!, "shared/konflikte/faelle.json").readText()).getJSONArray("faelle")
        assertEquals(true, cases.length() >= 27)
        val wrong = (0 until cases.length()).map { cases.getJSONObject(it) }.mapNotNull { case ->
            val result = Merge.merge(case.getString("art"), case.optJSONObject("ausgang"), case.getJSONObject("meins"), case.getJSONObject("deins"), "(Konflikt)")
            if (Merge.same(result.data, case.getJSONObject("ergebnis")) && result.copy == case.getBoolean("kopie")) null
            else "${case.getString("name")}: ${result.data} Kopie ${result.copy}"
        }
        assertEquals(emptyList<String>(), wrong)
    }

    /** The editor drops what it does not know; a block nobody touched must not count as changed because of that. */
    @Test
    fun untouchedBlocksKeepTheirForm() {
        val stored = JSONArray("""[{"t":"title","x":"A","spans":[]},{"t":"image","f":"1:a","w":300},{"t":"body","x":"c"}]""")
        val shown = listOf("""{"x":"A","t":"title"}""", """{"t":"image","f":"1:a"}""", """{"t":"body","x":"c"}""").map { JSONObject(it) }
        val typed = listOf(shown[0], shown[1], JSONObject("""{"t":"body","x":"c und mehr"}"""))
        val back = Merge.untouched(stored, shown, typed)
        assertEquals(300, back.getJSONObject(1).getInt("w"))
        assertEquals(true, back.getJSONObject(0).has("spans"))
        assertEquals("c und mehr", back.getJSONObject(2).getString("x"))
    }
}

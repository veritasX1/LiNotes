package io.github.veritasx1.linotes.data

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Card 3be0aa6a: a damaged key file is told as one – it neither ends LiNotes nor keeps it computing. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class KeyfileTest {
    private val account = E2E.Account.create()
    private val good = E2E.exportKeyfile("https://x.example", "erika", account, WORDS).toString()
    private fun read(text: String, words: String = WORDS) = E2E.importKeyfile(text.toByteArray(), words)
    private fun with(name: String, value: Any?) = JSONObject(good).put(name, value ?: JSONObject.NULL).toString()

    @Test fun aGoodOneOpens() {
        for (text in listOf(good, "\uFEFF$good", JSONObject(good).apply { remove("iterations") }.toString())) {
            val found = read(text)
            assertEquals("https://x.example", found.server); assertEquals("erika", found.username)
            assertArrayEquals(account.secret, found.account.secret)
        }
    }

    /** The same limits as on Ubuntu (linux/tests/test_schluesseldatei.py). */
    @Test fun theLimits() {
        assertEquals("erika", read(good + " ".repeat(65_536 - good.length)).username)
        assertEquals("told", told(good + " ".repeat(65_537 - good.length)))
        assertEquals("HTTPS://X.example", read(E2E.exportKeyfile("HTTPS://X.example", "erika", account, WORDS).toString()).server)
        for (rounds in listOf("600000", 600_000.5, 5_000_001)) assertEquals("$rounds", "told", told(with("iterations", rounds)))
    }

    @Test(timeout = 60_000) fun aDamagedOneIsTold() {
        val deep = "[".repeat(30_000)
        val cases = mapOf(
            "empty" to "", "cut" to good.take(good.length / 2), "no text" to "\u0000".repeat(300), "list" to "[]", "number" to "5", "null" to "null",
            "nested" to deep, "nested inside" to "{\"format\":$deep", "large" to good + " ".repeat(70_000),
            "no rounds" to with("iterations", 0), "fewer" to with("iterations", -5), "four billion" to with("iterations", 4_000_000_000L),
            "two billion" to with("iterations", 2_000_000_000), "1e30" to with("iterations", 1e30), "rounds as a word" to with("iterations", "xyz"), "rounds null" to with("iterations", null),
            "salt null" to with("salt", null), "salt" to with("salt", "!"), "box" to with("box", 7), "no box" to with("box", null), "format" to with("format", "x"),
        )
        for ((name, text) in cases) assertEquals(name, "told", told(text))
        assertEquals("other words", "told", told(good, "falsch"))
        assertEquals("server", "told", told(E2E.exportKeyfile("null", "erika", account, WORDS).toString()))
        assertEquals("name", "told", told(E2E.exportKeyfile("https://x.example", " ", account, WORDS).toString()))
        assertEquals("secret", "told", told(E2E.exportKeyfile("https://x.example", "erika", E2E.Account(ByteArray(3)), WORDS).toString()))
    }

    private fun told(text: String, words: String = WORDS) = try { read(text, words); "opened" } catch (failure: E2E.CryptoError) { "told" } catch (failure: Throwable) { failure.toString() }

    private companion object { const val WORDS = "richtig-und-lang" }
}

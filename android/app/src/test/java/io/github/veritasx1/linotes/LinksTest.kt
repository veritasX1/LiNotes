package io.github.veritasx1.linotes

import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.Links
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The usual kinds of addresses open at once, any other after asking (twin of test_gui_adressen.py). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class LinksTest {
    private val opened = mutableListOf<String>()
    private val state by lazy { FakeKeyStore.install(); AppState(SyncEngine(ApplicationProvider.getApplicationContext())).apply { launchLink = { opened += it } } }

    @Test
    fun usualAtOnce() {
        val usual = listOf("https://example.org/a?b=c", "HTTP://EXAMPLE.ORG", "mailto:erika@example.org", "tel:+49123", "limail:x", "lical:x", "linotes:x")
        for (address in usual) state.openLink(address)
        state.openLink(" www.example.org "); state.openLink("ht\u200Btps://example.org\n")
        assertEquals(usual + listOf("https://www.example.org", "https://example.org"), opened)
        assertEquals(null, state.askedLink)
    }

    @Test
    fun anyOtherOnlyAfterAsking() {
        for (address in listOf("file:///etc/hosts", "smb://server/x", "intent:#Intent;end", "content://x/y", "javascript:1", "example.org", "://x", "fi\u202Ele:/x")) {
            state.askedLink = null; state.openLink(address)
            assertEquals(address.replace("\u202E", ""), state.askedLink)
        }
        state.askedLink = null
        for (nothing in listOf("", "  ", "\u200B\n")) state.openLink(nothing)
        assertEquals(null, state.askedLink)
        assertEquals(emptyList<String>(), opened)
        assertEquals("😀 x", Links.address("😀 x"))
    }

    /** Of a very long address the end stays in view, too. */
    @Test
    fun aVeryLongOne() {
        val address = "smb://server/" + "x".repeat(5000) + "/ende.exe"
        assertEquals("smb://x", Links.shown("smb://x"))
        val shown = Links.shown(address)
        assertEquals(true, shown.startsWith("smb://server/xxx") && shown.endsWith("/ende.exe") && "${address.length - 1900} Zeichen" in shown && shown.length < 2100)
    }
}

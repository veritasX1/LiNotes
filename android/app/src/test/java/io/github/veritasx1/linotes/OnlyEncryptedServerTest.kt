package io.github.veritasx1.linotes

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.LiNotesApp
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Card 72e9c4bc: an http address is refused with a reason – here even one where a real LiNotes server answers. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class OnlyEncryptedServerTest {
    @get:Rule val compose = createComposeRule()
    @get:Rule val server = TestServer()

    private fun tried(address: String) {
        val state = AppState(SyncEngine(ApplicationProvider.getApplicationContext())).apply { signedIn = false }
        compose.setContent { LiNotesApp(state) }
        compose.onNode(hasSetTextAction()).performTextInput(address)
        compose.onNodeWithText("Weiter").performClick()
        compose.waitUntil(10_000) { compose.onAllNodesWithText("Einen Moment …").fetchSemanticsNodes().isEmpty() }
        compose.waitForIdle()
        assertEquals(1, compose.onAllNodesWithText("LiNotes verbindet sich nur verschlüsselt", substring = true).fetchSemanticsNodes().size)
        assertEquals("went on", 1, compose.onAllNodesWithText("Willkommen bei LiNotes").fetchSemanticsNodes().size)
    }

    @Test fun httpIsRefused() = tried(server.url)
    @Test fun alsoInCapitals() = tried(server.url.replace("http://", "HTTP://"))
}

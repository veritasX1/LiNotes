package io.github.veritasx1.linotes

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import io.github.veritasx1.linotes.ui.holdToDrag
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Card 097d8967: Android's font size changes while something that can be dragged is shown. Compose's own dragAndDropSource ended the app. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w400dp-h800dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class DensityTest {
    @get:Rule val compose = createComposeRule()

    @Test fun theDensityChanges() {
        var density by mutableStateOf(Density(2f, 1f)); var menus = 0
        compose.setContent { CompositionLocalProvider(LocalDensity provides density) { Box(Modifier.size(200.dp).testTag("row").holdToDrag("note:1") { menus++ }) } }
        for (next in listOf(Density(2f, 2f), Density(3f, 1f), Density(1f, 1f))) {
            compose.runOnIdle { density = next }
            compose.onNodeWithTag("row").assertIsDisplayed()
        }
        compose.onNodeWithTag("row").performTouchInput { longClick() }
        compose.runOnIdle { assertEquals("holding still opens the menu", 1, menus) }
    }
}

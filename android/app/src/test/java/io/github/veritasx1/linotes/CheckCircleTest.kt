package io.github.veritasx1.linotes

import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Canvas
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.drawscope.CanvasDrawScope
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.LayoutDirection
import io.github.veritasx1.linotes.ui.DarkPalette
import io.github.veritasx1.linotes.ui.LightPalette
import io.github.veritasx1.linotes.ui.checkCircle
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The check mark in lists is white on every colour, like the one in notes (card 3ff0061d). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class CheckCircleTest {
    private val side = 104

    /** The icon at 26 dp on a screen of 4 pixels per dp; the colour at the lower bend of the mark and at the top of the circle. */
    private fun drawn(checked: Boolean, accent: Color): Pair<Int, Int> {
        val image = ImageBitmap(side, side)
        CanvasDrawScope().draw(Density(4f), LayoutDirection.Ltr, Canvas(image), Size(side.toFloat(), side.toFloat())) { checkCircle(checked, accent, Color.Gray) }
        val radius = side / 2 - 1.5f
        val bitmap = image.asAndroidBitmap()
        return bitmap.getPixel((side / 2 - radius * 0.1f).toInt(), (side / 2 + radius * 0.38f).toInt()) to bitmap.getPixel(side / 2, side / 8)
    }

    @Test fun whiteOnEveryColour() {
        val colours = listOf(LightPalette, DarkPalette).flatMap { listOf(it.accent, it.red) } +
            listOf(0xFFFFCC00, 0xFFFF9500, 0xFF34C759, 0xFF007AFF, 0xFFAF52DE, 0xFFFF2D55, 0xFF8E8E93).map { Color(it) }
        for (c in colours) assertEquals("$c", Color.White.toArgb() to c.toArgb(), drawn(true, c))
    }

    @Test fun emptyWithoutAMark() = assertEquals(0, drawn(false, Color.Yellow).first)
}

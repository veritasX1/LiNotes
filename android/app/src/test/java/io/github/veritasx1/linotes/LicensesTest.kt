package io.github.veritasx1.linotes

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.linotes.data.Model
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.ui.AppState
import io.github.veritasx1.linotes.ui.DarkPalette
import io.github.veritasx1.linotes.ui.LiNotesApp
import io.github.veritasx1.linotes.ui.LightPalette
import io.github.veritasx1.linotes.ui.Route
import io.github.veritasx1.linotes.ui.onColor
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Cards e33723b6 (every library with its full text) and 44438bfb (contrast at least 4,5:1). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
class LicensesTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("linotes.shots") ?: "build/shots"

    @Test
    fun everyLibraryOpensItsText() {
        val sync = SyncEngine(ApplicationProvider.getApplicationContext()).apply { startLocal("Erika"); Model.ensureDefaults(this) }
        val state = AppState(sync).apply { signedIn = true }
        state.push(Route.Licenses)
        compose.setContent { LiNotesApp(state) }
        compose.waitForIdle()
        compose.onRoot().captureRoboImage("$out/lizenzen.png")
        for ((name, text) in listOf("libyuv" to "Copyright 2011 The LibYuv Project Authors. All rights reserved.", "CameraX" to "Apache License")) {
            compose.onNodeWithText(name).performClick()
            compose.waitForIdle()
            compose.onNodeWithText(text, substring = true).assertExists()
            compose.onRoot().captureRoboImage("$out/lizenz_$name.png")
            compose.onNodeWithText("Lizenzen").performClick()
            compose.waitForIdle()
        }
    }

    /** Card e54876f5: a library new in the package needs its licence. Then: tools/lizenzen/android.txt, tools/lizenzen.py. */
    @Test
    fun namesEverythingInThePackage() {
        val packed = System.getProperty("linotes.bestandteile").orEmpty().split(",").filter { it.isNotEmpty() }
        val json = JSONObject(File(System.getProperty("linotes.repo")!!, "shared/lizenzen/lizenzen.json").readText())
        val listed = json.getJSONArray("bestandteile").let { a -> List(a.length()) { a.getString(it) } }
        assertEquals(packed.sorted().joinToString("\n"), listed.sorted().joinToString("\n"))
    }

    @Test
    fun textIsReadable() {
        fun ratio(a: Color, b: Color): Float { val (dark, light) = listOf(a.compositeOver(b).luminance(), b.luminance()).sorted(); return (light + 0.05f) / (dark + 0.05f) }
        val weak = listOf(LightPalette, DarkPalette).flatMap { p ->
            listOf(p.background, p.surface).flatMap { under -> listOf("grau" to p.secondary, "rot" to p.red, "gelb" to p.accentText).map { (n, c) -> "$n ${p.dark}" to ratio(c, under) } } +
                // On the grey areas too (card 1e11bd59): board columns and the search field on the background, a bar in a note.
                listOf(p.background, p.surface).map { "grau auf Fläche ${p.dark}" to ratio(p.secondary, p.fill.compositeOver(it)) } +
                ("gelb auf Fläche ${p.dark}" to ratio(p.accentText, p.fill.compositeOver(p.surface))) +
                ("Knopf ${p.dark}" to ratio(onColor(p.accent), p.accent)) + ("Zahl ${p.dark}" to ratio(Color.White, LightPalette.red))
        }.filter { it.second < 4.5f }
        assertEquals(emptyList<Any>(), weak)
    }
}

package io.github.veritasx1.linotes.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/** One button behind a row: label, colour, what it does. */
data class SwipeAction(val label: String, val glyph: Glyph, val color: Color, val run: () -> Unit)

/** The colours of the buttons, in light and dark: white words are readable on them. */
val SWIPE_RED = Color(0xFFD70015)
val SWIPE_INDIGO = Color(0xFF5856D6)

/**
 * Swiping a row like in Apple's Notes (card 3950bd32): to the left the buttons appear behind it, and only a tap on one does
 * something – however far the row is pulled, nothing is deleted by the swipe itself. To the right [leading] happens at once.
 * Only one row is open at a time ([open]); a tap on it closes it. The buttons are also actions of the row for those who cannot swipe.
 */
@Composable
fun SwipeRow(key: String, open: String?, onOpen: (String?) -> Unit, leading: SwipeAction?, trailing: List<SwipeAction>, content: @Composable () -> Unit) {
    val density = LocalDensity.current
    val button = with(density) { (84.dp * density.fontScale.coerceIn(1f, 2f)).toPx() }
    val trailingWidth = button * trailing.size
    val offset = remember(key) { Animatable(0f) }
    val scope = rememberCoroutineScope()
    // Another row opened, or this one was closed from outside.
    LaunchedEffect(key, open) { if (open != key && offset.value != 0f) offset.animateTo(0f, tween(180)) }

    fun settle(velocity: Float) = scope.launch {
        val x = offset.value
        when {
            x < 0 && (x < -trailingWidth / 2 || velocity < -1500f) -> { onOpen(key); offset.animateTo(-trailingWidth, tween(180)) }
            leading != null && x > button * 0.8f -> { leading.run(); onOpen(null); offset.animateTo(0f, tween(220)) }
            else -> { if (open == key) onOpen(null); offset.animateTo(0f, tween(180)) }
        }
    }
    fun choose(action: SwipeAction) { scope.launch { offset.snapTo(0f) }; onOpen(null); action.run() }

    Box(Modifier.fillMaxWidth().clipToBounds().semantics {
        customActions = (listOfNotNull(leading) + trailing).map { a -> CustomAccessibilityAction(a.label) { a.run(); true } }
    }) {
        // Built only while the row is moved: for every row it would cost time while scrolling (LiMail, card 45ec0bca).
        if (offset.value != 0f) Row(Modifier.matchParentSize()) {
            if (leading != null && offset.value > 0) Box(Modifier.fillMaxHeight().width(with(density) { offset.value.toDp() }).background(leading.color).clipToBounds(),
                contentAlignment = Alignment.Center) { GlyphIcon(leading.glyph, onColor(leading.color), 22.dp) }
            Box(Modifier.weight(1f))
            val shown = (-offset.value).coerceAtLeast(0f) / trailing.size
            if (shown > 0) for (action in trailing) {
                Box(Modifier.fillMaxHeight().width(with(density) { shown.toDp() }).background(action.color).clipToBounds()
                    .clickable(role = Role.Button) { choose(action) }, contentAlignment = Alignment.Center) {
                    Column(Modifier.wrapContentWidth(unbounded = true), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                        GlyphIcon(action.glyph, Color.White, 20.dp)
                        // The word once its button is wide enough, never cut.
                        if (shown > button * 0.9f) Text(action.label, style = Type.footnote, color = Color.White, maxLines = 1, softWrap = false)
                    }
                }
            }
        }
        Box(Modifier.offset { IntOffset(offset.value.roundToInt(), 0) }
            .draggable(rememberDraggableState { delta ->
                scope.launch { offset.snapTo((offset.value + delta).coerceIn(-trailingWidth * 1.15f, if (leading == null) 0f else button * 1.3f)) }
            }, Orientation.Horizontal, onDragStarted = { if (open != key) onOpen(null) }, onDragStopped = { velocity -> settle(velocity) })) {
            content()
            // Open: a tap anywhere on the row closes it instead of opening the note.
            if (open == key) Box(Modifier.matchParentSize().pointerInput(key) { detectTapGestures { onOpen(null) } })
        }
    }
}

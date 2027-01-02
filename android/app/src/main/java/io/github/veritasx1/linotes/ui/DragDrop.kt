package io.github.veritasx1.linotes.ui

import android.content.ClipData
import android.content.ClipDescription
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.draganddrop.dragAndDropTarget
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.awaitLongPressOrCancellation
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draganddrop.DragAndDropEvent
import androidx.compose.ui.draganddrop.DragAndDropTarget
import androidx.compose.ui.draganddrop.mimeTypes
import androidx.compose.ui.draganddrop.toAndroidDragEvent
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp

/** Like iOS: press and hold, then release = context menu (onLongClick); press, hold and
 *  move = drag `payload` ("<kind>:<id>") somewhere, e.g. onto a folder. Taps stay with
 *  the clickable before this modifier.
 *  The drag is started here and not by Compose's dragAndDropSource: in Compose 1.7 that one ends the app when the density changes
 *  while it is shown, e.g. by Android's font size (card 097d8967; mended in 1.8). */
@Composable
fun Modifier.holdToDrag(payload: String, onLongClick: (() -> Unit)?): Modifier {
    val menu by rememberUpdatedState(onLongClick)
    val dragged by rememberUpdatedState(payload)
    val shadow by rememberUpdatedState(palette.accent.copy(alpha = 0.35f).toArgb())
    val view = LocalView.current
    return pointerInput(view) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            val press = awaitLongPressOrCancellation(down.id) ?: return@awaitEachGesture
            while (true) {
                // Initial pass: after a long press the clickable must not see the release as a tap.
                val change = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull { it.id == press.id } ?: break
                if (!change.pressed) {
                    change.consume()
                    menu?.invoke()
                    break
                }
                if ((change.position - press.position).getDistance() > viewConfiguration.touchSlop) {
                    change.consume()
                    view.startDragAndDrop(ClipData.newPlainText("linotes", dragged), DragShadow(size.width, size.height, 10.dp.toPx(), shadow), null, 0)
                    break
                }
            }
        }
    }
}

/** A plain rounded area as large as the row, held in its middle. Not a picture of the content: that one
 *  stayed empty while e.g. a thumbnail inside was still loading. */
private class DragShadow(private val width: Int, private val height: Int, private val corner: Float, color: Int) : android.view.View.DragShadowBuilder() {
    private val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { this.color = color }
    override fun onProvideShadowMetrics(size: android.graphics.Point, touch: android.graphics.Point) {
        size.set(maxOf(1, width), maxOf(1, height)); touch.set(size.x / 2, size.y / 2)
    }
    override fun onDrawShadow(canvas: android.graphics.Canvas) = canvas.drawRoundRect(0f, 0f, width.toFloat(), height.toFloat(), corner, corner, paint)
}

/** Highlights while something acceptable is dragged over it; onDrop(payload) moves it. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Modifier.dropZone(accept: (String) -> Boolean, onDrop: (String) -> Unit): Modifier {
    val colors = palette
    var hovering by remember { mutableStateOf(false) }
    val currentAccept by rememberUpdatedState(accept)
    val currentDrop by rememberUpdatedState(onDrop)
    val target = remember {
        object : DragAndDropTarget {
            fun payload(event: DragAndDropEvent): String? =
                event.toAndroidDragEvent().clipData?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.text?.toString()

            override fun onEntered(event: DragAndDropEvent) { hovering = true }
            override fun onExited(event: DragAndDropEvent) { hovering = false }
            override fun onEnded(event: DragAndDropEvent) { hovering = false }
            override fun onDrop(event: DragAndDropEvent): Boolean {
                hovering = false
                val value = payload(event) ?: return false
                if (!currentAccept(value)) return false
                currentDrop(value)
                return true
            }
        }
    }
    return dragAndDropTarget(
        shouldStartDragAndDrop = { event -> ClipDescription.MIMETYPE_TEXT_PLAIN in event.mimeTypes() },
        target = target,
    ).then(if (hovering) Modifier.background(colors.accent.copy(alpha = 0.25f)) else Modifier)
}

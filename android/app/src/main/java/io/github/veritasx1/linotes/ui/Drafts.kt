package io.github.veritasx1.linotes.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import io.github.veritasx1.linotes.data.SyncEngine
import io.github.veritasx1.linotes.data.SyncObject

/* Card 9250058b: turning the phone, dark mode or Android ending the app in the background lose nothing that was typed. What counts
 * only with "Sichern" is a rememberSaveable; what every way out saves is saved on the way out. Android keeps the former in its
 * memory: never a password, nothing out of a locked note. */

/** The object a menu or dialog is open for (null: closed); kept as its id, gone when the object is. */
@Composable
internal fun rememberObject(sync: SyncEngine): MutableState<SyncObject?> =
    rememberSaveable(saver = Saver<MutableState<SyncObject?>, String>(save = { it.value?.id.orEmpty() }, restore = { mutableStateOf(sync.get(it)) })) { mutableStateOf<SyncObject?>(null) }

/** The same together with what is to be made in it. */
@Composable
internal fun rememberObjectAnd(sync: SyncEngine): MutableState<Pair<SyncObject, String>?> = rememberSaveable(saver = listSaver<MutableState<Pair<SyncObject, String>?>, String>(
    { state -> state.value?.let { listOf(it.first.id, it.second) } ?: listOf("", "") }, { (id, what) -> mutableStateOf(sync.get(id)?.let { it to what }) },
)) { mutableStateOf<Pair<SyncObject, String>?>(null) }

/** Runs when the app goes to the background or the window is made anew – before the notes are locked and sent. */
@Composable
internal fun OnLeaving(action: () -> Unit) {
    val latest by rememberUpdatedState(action)
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) latest() }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer) }
    }
}

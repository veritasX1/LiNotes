package io.github.veritasx1.linotes.ui

import io.github.veritasx1.linotes.i18n.tr
import io.github.veritasx1.linotes.i18n.trn

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.flow.StateFlow

@Composable
fun <T> StateFlow<T>.collectAsStateCompat(): State<T> = collectAsState()

@Composable
fun LiNotesApp(state: AppState) {
    LiNotesTheme {
        val colors = palette
        val revision by state.sync.revision.collectAsState()
        LaunchedEffect(revision) { state.lockOutdated() }
        // Unlocked notes lock again after a few minutes without use (like Apple).
        LaunchedEffect(Unit) {
            while (true) { kotlinx.coroutines.delay(30_000); state.checkAutoLock() }
        }
        // @-mentions by others in shared notes become notifications.
        val context = androidx.compose.ui.platform.LocalContext.current
        LaunchedEffect(revision) { if (state.signedIn) Mentions.check(context, state) }
        LaunchedEffect(Unit) {
            state.sync.requests.collect { request -> if (state.incoming.none { it.optString("channel") == request.optString("channel") }) state.incoming.add(request) }
        }
        Box(Modifier.fillMaxSize().background(colors.background)) {
            if (!state.signedIn) {
                OnboardingScreen(state)
            } else {
                BackHandler(enabled = state.stack.size > 1) { state.pop() }
                val route = state.route
                val depth = state.stack.size
                val onEditor = route is Route.Editor || route is Route.ListDetail || route is Route.Board || route is Route.Settings ||
                    route is Route.People || route is Route.Verify || route is Route.Share || route is Route.Help || route is Route.Licenses || route is Route.Connect
                val unsaved by state.sync.unsaved.collectAsState()
                val said = onEditor && unsaved
                Column(Modifier.fillMaxSize()) {
                    if (said) SyncBanner(state, onlyUnsaved = true)
                    // The line above has already left room for the status bar.
                    Box(Modifier.weight(1f).then(if (said) Modifier.consumeWindowInsets(WindowInsets.statusBars) else Modifier)) {
                        AnimatedContent(
                            targetState = Triple(state.tab, depth, route),
                            transitionSpec = {
                                if (initialState.first != targetState.first) fadeIn(tween(120)) togetherWith fadeOut(tween(120))
                                else if (targetState.second > initialState.second)
                                    slideInHorizontally(tween(260)) { it } togetherWith slideOutHorizontally(tween(260)) { -it / 3 }
                                else slideInHorizontally(tween(260)) { -it / 3 } togetherWith slideOutHorizontally(tween(260)) { it }
                            },
                            label = "navigation",
                        ) { (_, _, current) ->
                            when (current) {
                                Route.Folders -> FoldersScreen(state, revision)
                                is Route.NoteList -> NoteListScreen(state, current.key, revision, current.query)
                                is Route.Editor -> EditorScreen(state, current.noteId, revision, current.heading)
                                Route.Lists -> ListsScreen(state, revision)
                                is Route.ListDetail -> ListDetailScreen(state, current.listId, revision)
                                Route.Boards -> BoardsScreen(state, revision)
                                is Route.Board -> BoardScreen(state, current.boardId, revision)
                                Route.Plans -> PlansScreen(state, revision)
                                is Route.Plan -> PlanScreen(state, current.planId, revision)
                                Route.Settings -> SettingsScreen(state, revision)
                                Route.People -> PeopleScreen(state, revision)
                                is Route.Verify -> VerifyScreen(state, current.userId)
                                is Route.Share -> ShareScreen(state, current.objectId, revision)
                                Route.Help -> HelpScreen(state)
                                Route.Licenses -> LicensesScreen(state)
                                Route.Connect -> OnboardingScreen(state, connecting = true)
                            }
                        }
                    }
                    if (!onEditor) {
                        SyncBanner(state)
                        // Only news from others, like a message badge – gone once the lists were looked at.
                        if (state.tab == 1) LaunchedEffect(revision) { state.sync.listsSeen = io.github.veritasx1.linotes.data.Model.now() + 1 }
                        val openItems = if (state.tab == 1) 0 else state.sync.newListItems()
                        TabBar(listOf(
                            TabItem(Glyph.Notes, tr("Notizen")),
                            TabItem(Glyph.Cart, tr("Listen"), openItems),
                            TabItem(Glyph.Board, tr("Aufgaben")),
                            TabItem(Glyph.Table, tr("Pläne")),
                        ), state.tab) { state.openTab(it) }
                    }
                }
            }
            if (state.signedIn) {
                IncomingRequests(state)
                // Above the tab bar or the editor's toolbar (and the keyboard).
                UploadBanner(state, Modifier.align(Alignment.BottomCenter).imePadding().navigationBarsPadding().padding(bottom = 64.dp))
                QuickLookOverlay(state)
            }
            QrScannerOverlay(state)
            SyncNotices(state)
            LinkQuestion(state)
            UndoBar(state)
            DeletionQuestion(state)
            Toast(state.toast)
        }
    }
}

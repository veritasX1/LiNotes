"""Was die App bei beschädigter Datei, abgelehnten und gleichzeitigen Änderungen zeigt (Karten a8302e6f, 8c843b1c,
bb77f3d7, d614aaa6). Echtes Fenster, erfundene Daten, kein Server: python3 tests/test_gui_abgleich.py [--shots DIR]"""

import atexit
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
atexit.register(shutil.rmtree, TMP, True)
for name in ("DATA", "CACHE", "CONFIG"):
    os.environ[f"XDG_{name}_HOME"] = os.path.join(TMP, name)
os.environ.setdefault("LINOTES_LANGUAGE", "de")          # test_gui_schmal asks for the others
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Graphene, Gtk  # noqa: E402

from linotes import application, e2e, kanban, security_ui, sync  # noqa: E402

KEYS = {}
sync.store_credentials = lambda server, username, token, secret: KEYS.update(one=(token or "t", secret))
sync.load_credentials = lambda *args: KEYS.get("one", (None, None))
sync.clear_credentials = lambda *args: KEYS.clear()
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
SWALLOWED = []
sys.excepthook = lambda *error: (SWALLOWED.append(error), traceback.print_exception(*error))


def until(check, what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)
    raise AssertionError("nicht eingetreten: " + what)


def pause(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


def shot(window, name):
    if not SHOTS:
        return
    pause(0.6)
    paintable, node = Gtk.WidgetPaintable(widget=window), None
    for _ in range(40):          # on a busy computer nothing may be drawn yet
        snapshot = Gtk.Snapshot()
        width, height = window.get_width(), window.get_height()
        paintable.snapshot(snapshot, width, height)
        if node := snapshot.to_node():
            break
        pause(0.1)
    texture = window.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, width, height))
    texture.save_to_png(os.path.join(SHOTS, f"ln-{name}.png"))


def widgets(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from widgets(child)
        child = child.get_next_sibling()


def visible_texts(window):
    return [w.get_label() for w in widgets(window) if isinstance(w, Gtk.Label) and w.get_mapped()]


def shows(window, text):
    return any(text in (label or "") for label in visible_texts(window))


def press(window, label):
    button = next(w for w in widgets(window) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == label)
    button.emit("clicked")


def text(*lines):
    return {"body": [{"t": "title" if n == 0 else "body", "x": x} for n, x in enumerate(lines)], "folder": "notes--1", "modified": time.time()}


def type_at_end(editor, words):
    editor.buffer.insert(editor.buffer.get_end_iter(), words)


def lines(engine, note_id):
    return [block["x"] for block in engine.get(note_id)["data"]["body"]]


def main():
    # A damaged file, the previous one is fine.
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    note = first.put("note", text("Einkauf", "Brot", "Milch"), notify=False)["id"]
    first.save()
    first.put("note", text("Zweite Notiz"), notify=False)
    first.save()
    first.save_timer.cancel()
    first.path.write_text('{"server": "", "user"')

    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    engine = app.sync
    until(lambda: shows(window, "war beschädigt"), "Hinweis auf die beschädigte Datei")
    assert shows(window, "vorige Fassung") and shows(window, "Sie liegt in")
    shot(window, "beschaedigt")
    press(window, "OK")
    until(lambda: not shows(window, "war beschädigt"), "Hinweis zu")
    assert engine.get(note), "Notiz aus der vorigen Fassung"

    # Refused changes: banner, list, try again, discard.
    engine.state["pending"] = [dict(c, rejected="too-large") if c["id"] == note else c for c in engine.state["pending"]]
    engine.emit({note})
    until(lambda: window.rejected_banner.get_revealed(), "Banner")
    assert window.rejected_banner.get_title() == "Eine Änderung wurde nicht übertragen"
    shot(window, "abgelehnt-banner")
    window.show_rejected()
    until(lambda: shows(window, "Zu groß für den Server"), "Liste der Abgelehnten")
    assert shows(window, "Einkauf")
    shot(window, "abgelehnt-liste")
    press(window, "Verwerfen")
    until(lambda: shows(window, "Deine Änderung verwerfen?"), "Rückfrage")
    pause(0.5)
    press(window, "Abbrechen")
    pause(0.5)
    window.show_rejected()
    until(lambda: shows(window, "Zu groß für den Server"), "Liste erneut")
    press(window, "Erneut versuchen")
    until(lambda: not window.rejected_banner.get_revealed(), "Banner weg")
    assert not engine.rejected()

    # Someone changes another paragraph while I type: both are in the note and in the editor.
    window.open_note(note)
    editor = window.note_pane.editor
    until(lambda: window.current_note == note and editor.to_blocks(), "Notiz offen")
    type_at_end(editor, " und Käse")
    assert editor.edit_source is not None
    engine.put("note", dict(engine.get(note)["data"], **text("Einkauf Samstag", "Brot", "Milch")), None, note)
    editor.flush()
    assert lines(engine, note) == ["Einkauf Samstag", "Brot", "Milch und Käse"], lines(engine, note)
    until(lambda: [b["x"] for b in editor.to_blocks()] == lines(engine, note), "Editor zeigt beides")
    # The same paragraph: mine stays as a copy.
    type_at_end(editor, " meins")
    engine.put("note", dict(engine.get(note)["data"], **text("Einkauf Samstag", "Brot", "Milch deins")), None, note)
    editor.flush()
    assert lines(engine, note)[-1] == "Milch deins"
    copy = next(n for n in engine.objects("note") if n["data"].get("conflict"))
    assert lines(engine, copy["id"]) == ["Einkauf Samstag (Konflikt)", "Brot", "Milch und Käse meins"]
    until(lambda: shows(window, "Gleichzeitig geändert"), "Hinweis auf die Kopie")
    pause(1.5)
    shot(window, "gleichzeitig")

    # A card open here, a comment from someone else: closing the dialog keeps it.
    board = engine.objects("board")[0]
    column = kanban.model.board_columns(engine, board["id"])[0]["id"]
    card = engine.put("card", {"board": board["id"], "column": column, "title": "Karte", "notes": "Text", "order": 1})["id"]
    window.select("board:" + board["id"])
    dialog = kanban.CardDialog(window.board_view, engine.get(card))
    dialog.present(window)
    until(lambda: dialog.get_mapped(), "Karte offen")
    engine.update(card, notes="Text\n[Ben] Kommentar")
    dialog.title_row.set_text("Karte neu")
    dialog.close()
    until(lambda: engine.get(card)["data"]["title"] == "Karte neu", "Titel gesichert")
    assert engine.get(card)["data"]["notes"] == "Text\n[Ben] Kommentar", engine.get(card)["data"]

    # A plan edited here and elsewhere.
    grid = {"name": "Plan", "mode": "grid", "cols": {"type": "free", "labels": ["a", "b"]}, "rows": ["r"], "cells": [[None, None]]}
    plan = engine.put("plan", grid)["id"]
    window.select("plan:" + plan)
    window.plan_view.change({**grid, "cells": [[None, {"x": "ich", "k": None}]]})
    engine.put("plan", {**grid, "cells": [[{"x": "du", "k": None}, None]]}, None, plan)
    window.plan_view.flush()
    assert engine.get(plan)["data"]["cells"] == [[{"x": "du", "k": None}, {"x": "ich", "k": None}]]

    # Sharing a folder with a locked note says what stays private.
    identity = e2e.Identity()
    engine.state["users"].append({"id": 2, "username": "ben", "name": "Ben", "identity": identity.public})
    folder = engine.put("folder", {"name": "Reise"})["id"]
    engine.put("note", {"enc": {"n": "bg==", "c": "Yw=="}, "title": "Zu", "folder": folder})
    share = security_ui.ShareDialog(window, engine.get(folder))
    share.present(window)
    until(lambda: shows(window, "Gesperrte Notizen darin bleiben privat."), "Hinweis beim Teilen")
    shot(window, "teilen-gesperrt")
    share.close()
    pause(0.3)
    # Started without a connection, the trash is left alone: maybe the note was taken out on another device (card 2ef6331f).
    old = engine.put("note", {**text("Lange im Papierkorb"), "trashed": time.time() - 40 * 86400}, notify=False)["id"]
    told, window.toast = [], lambda message, *_more: told.append(message)
    real = engine.sync_now

    def offline():
        raise sync.OfflineError()
    engine.sync_now = offline
    window.enter_main()
    until(lambda: any("Offline" in message for message in told), "Hinweis ohne Netz")
    pause(0.3)
    assert engine.get(old), "ohne Netz nicht aufgeräumt"
    engine.sync_now = real
    window.enter_main()
    until(lambda: engine.get(old) is None, "nach dem Abgleich aufgeräumt")
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED, "Fehler in einem Klick"


if __name__ == "__main__":
    main()
    print("ALLES OK")

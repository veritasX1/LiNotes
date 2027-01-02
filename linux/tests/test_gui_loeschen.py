"""Nothing with contents goes without a question, and the question says what goes (card bdbca841, twin of DeleteAskedTest.kt).
Real window, made-up data, no server: python3 tests/test_gui_loeschen.py [--shots DIR]"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Adw, Gio, Gtk, pause, shot, text, until, visible_texts, widgets  # noqa: E402
from gi.repository import Gdk  # noqa: E402
from linotes import application, deleting, kanban, sync  # noqa: E402


def words(engine):
    """Each kind, with nothing, one and more in it, alone and shared."""
    def shared(obj):
        return dict(obj, share="s1")
    board = engine.put("board", {"name": "Umzug"})
    column = engine.put("column", {"board": board["id"], "name": "Offen"})
    title, message = (lambda obj: deleting.delete_title(engine, obj)), (lambda obj: deleting.delete_message(engine, obj))
    assert title(board) == "Board „Umzug“ löschen?" and title(shared(board)) == "Geteiltes Board „Umzug“ löschen?"
    assert message(board) == "Das Board wird endgültig gelöscht."
    assert message(shared(board)) == "Das Board wird endgültig gelöscht, auch bei allen, mit denen es geteilt ist."
    card = engine.put("card", {"board": board["id"], "column": column["id"], "title": "Kiste", "evidence": [{}, {}]})
    assert message(board) == "Das Board und seine Karte werden endgültig gelöscht."
    assert message(column) == "Die Spalte und ihre Karte werden endgültig gelöscht."
    engine.put("card", {"board": board["id"], "column": column["id"], "title": "Zwei"})
    assert message(shared(column)) == "Die Spalte und ihre 2 Karten werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist."
    assert title(card) == "Karte „Kiste“ löschen?" and message(card) == "Die Karte und ihre 2 Nachweise werden endgültig gelöscht."
    shopping = engine.put("list", {"name": "Einkauf"})
    engine.put("item", {"list": shopping["id"], "text": "Milch"})
    assert message(shopping) == "Die Liste und ihr Eintrag werden endgültig gelöscht."
    assert message(engine.put("plan", {"name": "Schicht"})) == "Der Plan wird endgültig gelöscht."
    long = title(engine.put("plan", {"name": "x" * 300}))
    assert len(long) < 90 and long.endswith("…“ löschen?"), long
    assert message(engine.put("folder", {"name": "Leer"})) == "Der Ordner ist leer."
    # A shared folder: gone for the others, too – and what stays is said whether there are notes in it or not.
    folder = engine.put("folder", {"name": "Reise"})
    gone, stays = "Der Ordner verschwindet auch bei allen, mit denen er geteilt ist.", " Listen, Boards und Pläne bleiben ohne Ordner erhalten."
    assert title(shared(folder)) == "Geteilten Ordner „Reise“ löschen?" and message(shared(folder)) == gone, message(shared(folder))
    plan = engine.put("plan", {"name": "Ablauf", "folder": folder["id"]})
    assert message(shared(folder)) == gone + stays, message(shared(folder))
    notes = [engine.put("note", {**text("Zug"), "folder": folder["id"]})]
    assert message(shared(folder)) == gone + " Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“." + stays, message(shared(folder))
    notes.append(engine.put("note", {**text("Hotel"), "folder": folder["id"]}))
    assert message(shared(folder)) == gone + " 2 Notizen daraus liegen danach 30 Tage in „Zuletzt gelöscht“." + stays, message(shared(folder))
    for obj in (plan, *notes):
        engine.delete(obj["id"])
    for obj in engine.objects():
        if obj["kind"] in ("board", "column", "card", "list", "item", "plan", "folder"):
            engine.delete(obj["id"])


def only_in_one_place():
    """No window deletes by itself. Left: notes (after their own question, or an empty new one) and the 30 days of „Zuletzt gelöscht“."""
    found = [f"{path.name}: {line.strip()}" for path in sorted(Path(deleting.__file__).parent.glob("*.py")) if path.name not in ("deleting.py", "sync.py")
             for line in path.read_text("utf-8").splitlines() if re.search(r"\bsync\.delete\(", line)]
    assert len(found) == 3 and all(line.startswith("window.py") and "note" in line for line in found), found


def main():
    only_in_one_place()
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    words(engine)
    board = engine.put("board", {"name": "Umzug & <Garten>"})["id"]
    column = engine.put("column", {"board": board, "name": "Offen"})["id"]
    first, second = [engine.put("card", {"board": board, "column": column, "title": name, "order": n, **more})["id"] for n, (name, more) in
                     enumerate((("Kiste", {"files": [{"f": "a", "n": "plan.pdf", "s": 1}, {"f": "b", "n": "foto.pdf", "s": 1}]}), ("Lampe", {})))]
    other = engine.put("board", {"name": "Anderes"})["id"]
    engine.put("card", {"board": other, "title": "Bleibt"})
    shopping = engine.put("list", {"name": "Einkauf", "kind": "shopping"})["id"]
    milk = engine.put("item", {"list": shopping, "text": "Milch", "done": True, "order": 3.5})["id"]
    bread = engine.put("item", {"list": shopping, "text": "Brot", "done": False, "order": 1})["id"]
    folder = engine.put("folder", {"name": "Reise"})["id"]
    sub = engine.put("folder", {"name": "Rom", "parent": folder})["id"]
    note = engine.put("note", {**text("Zug"), "folder": sub})["id"]
    kept = [engine.put(kind, {"name": kind, "folder": sub})["id"] for kind in ("list", "board", "plan")]
    table = engine.put("plan", {"name": "Schicht", "mode": "grid", "rows": ["Früh", "Spät"], "cols": {"type": "free", "labels": ["Mo", "Di"]},
                                "cells": [[{"x": "Tom"}, None], [None, {"x": "Mia"}]]})["id"]
    line = engine.put("plan", {"name": "Ablauf", "mode": "timeline", "tasks": [{"x": "Packen", "from": "2027-01-04", "to": "2027-01-05"},
                                                                             {"x": "Fertig", "m": True, "from": "2027-01-06"}]})["id"]
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    pause(1)

    def question():
        found = [w for root in (window, *window.get_dialogs()) for w in [root] if isinstance(w, Adw.AlertDialog)]
        return found[-1] if found else None

    def asked(title, message):
        until(question, "Nachfrage: " + title)
        pause(0.4)
        assert (question().get_heading(), question().get_body()) == (title, message), (question().get_heading(), question().get_body())
        assert question().get_close_response() == "cancel" and question().get_default_response() == "cancel"
        assert not question().get_body_use_markup() and not question().get_heading_use_markup()

    def answer(label):
        next(w for w in widgets(question()) if isinstance(w, Gtk.Button) and w.get_label() == label).emit("clicked")
        until(lambda: question() is None, "Nachfrage zu")
        pause(0.2)

    def enter():
        """What the Enter key does."""
        default, focus = question().get_default_widget(), question().get_root().get_focus()
        pressed = [w.get_label() for w in (default, focus) if isinstance(w, Gtk.Button)]
        assert pressed and set(pressed) == {"Abbrechen"}, pressed
        answer("Abbrechen")

    # A card, from its own dialog; the dialog stays after „Abbrechen“.
    window.select("board:" + board)
    pause(0.5)
    view = window.board_view
    dialog = kanban.CardDialog(view, engine.get(first))
    dialog.present(window)
    pause(0.5)
    dialog.remove_file(0)
    asked("„plan.pdf“ löschen?", "Die Datei wird von der Karte gelöscht.")
    answer("Abbrechen")
    assert len(engine.get(first)["data"]["files"]) == 2
    dialog.remove_file(0)
    asked("„plan.pdf“ löschen?", "Die Datei wird von der Karte gelöscht.")
    engine.update(first, files=list(reversed(engine.get(first)["data"]["files"])))      # the order changed meanwhile
    answer("Löschen")
    assert [f["f"] for f in engine.get(first)["data"]["files"]] == ["b"], engine.get(first)["data"]["files"]
    button = next(w for w in widgets(dialog) if isinstance(w, Gtk.Button) and w.get_label() == "Karte löschen …")
    button.emit("clicked")
    asked("Karte „Kiste“ löschen?", "Die Karte wird endgültig gelöscht.")
    shot(window, "loeschen-karte")
    enter()
    assert engine.get(first) and window.get_visible_dialog() is dialog
    button.emit("clicked")
    until(question, "Nachfrage")
    answer("Löschen")
    until(lambda: window.get_visible_dialog() is None, "Karte zu")
    assert engine.get(first) is None and engine.get(second)

    # A column, then the whole board; what comes in while the question stands is counted and deleted too.
    view.delete_column(column)
    asked("Spalte „Offen“ löschen?", "Die Spalte und ihre Karte werden endgültig gelöscht.")
    answer("Abbrechen")
    window.menu_target = board
    window.delete_object()
    asked("Board „Umzug & <Garten>“ löschen?", "Das Board und seine Karte werden endgültig gelöscht.")
    engine.put("card", {"board": board, "column": "weg", "title": "Nachzügler"})
    asked("Board „Umzug & <Garten>“ löschen?", "Das Board und seine 2 Karten werden endgültig gelöscht.")
    shot(window, "loeschen-board")
    before = len(engine.listeners)
    answer("Abbrechen")
    assert len(engine.listeners) == before - 1, "hört weiter zu"
    assert engine.get(board) and len([c for c in engine.objects("card") if c["data"]["board"] == board]) == 2
    window.delete_object()
    until(question, "Nachfrage")
    answer("Löschen")
    assert engine.get(board) is None and engine.get(column) is None
    assert [c["data"]["title"] for c in engine.objects("card")] == ["Bleibt"]

    # One entry of a list goes at once and comes back whole, as a new one; the done ones after a question.
    window.select("list:" + shopping)
    pause(0.5)
    # Changed and only left: kept. Emptied and only left: the old text stays (115-1). Only Enter on an empty one takes it away.
    def row():
        return next(w for w in widgets(window.list_view) if type(w).__name__ == "ItemRow" and w.item_id == milk)
    label = row().label
    label.start_editing()
    label.set_text("2 Milch")
    label.stop_editing(True)
    pause(0.3)
    assert engine.get(milk)["data"]["text"] == "2 Milch"
    label = row().label
    label.start_editing()
    label.set_text("  ")
    label.stop_editing(True)
    pause(0.3)
    assert engine.get(milk)["data"]["text"] == "2 Milch" and row().label.get_text() == "2 Milch" and window.undo is None
    one = row()
    one.label.start_editing()
    one.label.set_text("")
    one.on_key(None, Gdk.KEY_Return, 0, 0)
    one.label.stop_editing(True)
    until(lambda: engine.get(milk) is None and "„2 Milch“ gelöscht" in visible_texts(window), "gelöscht mit der Eingabetaste")
    next(w for w in widgets(window) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == "Rückgängig").emit("clicked")
    until(lambda: window.undo is None, "Hinweis weg")
    pause(0.3)
    milk = next(i["id"] for i in engine.objects("item") if i["data"].get("text") == "2 Milch")
    engine.update(milk, text="Milch")
    pause(0.3)
    was = dict(engine.get(milk)["data"])
    window.list_view.remove(bread)
    until(lambda: "„Brot“ gelöscht" in visible_texts(window), "Hinweis Brot")
    window.list_view.remove(milk)
    until(lambda: "„Milch“ gelöscht" in visible_texts(window), "Hinweis Milch sofort, nicht erst nach dem ersten")
    assert question() is None and engine.get(milk) is None
    shot(window, "loeschen-rueckgaengig")
    def backs():
        return [w for w in widgets(window) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == "Rückgängig"]
    until(lambda: len(backs()) == 1, "der erste Hinweis ist ausgeblendet")
    backs()[0].emit("clicked")
    pause(0.3)
    items = [i for i in engine.objects("item") if i["data"]["list"] == shopping]
    assert [i["data"] for i in items] == [was] and items[0]["id"] != milk, items
    until(lambda: window.undo is None, "Hinweis weg")
    window.list_view.clear_done()
    asked("Erledigte in „Einkauf“ löschen?", "1 Eintrag wird endgültig gelöscht.")
    answer("Abbrechen")
    assert engine.get(items[0]["id"])
    window.list_view.clear_done()
    until(question, "Nachfrage")
    answer("Löschen")
    assert not [i for i in engine.objects("item") if i["data"]["list"] == shopping]

    # A folder: notes to „Zuletzt gelöscht“; lists, boards and plans stay, without it.
    window.menu_target = folder
    window.delete_object()
    asked("Ordner „Reise“ und seine Unterordner löschen?",
          "Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.")
    answer("Löschen")
    assert engine.get(folder) is None and engine.get(sub) is None and engine.get(note)["data"]["trashed"]
    assert [engine.get(one)["data"].get("folder") for one in kept] == [None] * 3, "Plan hängt am gelöschten Ordner"

    # Parts of a plan.
    plan = window.plan_view
    window.select("plan:" + table)
    pause(0.5)
    plan.ask_row(1)
    asked("„Spät“ löschen?", "Die Zeile wird mit allen Einträgen gelöscht.")
    answer("Abbrechen")
    assert plan.data["rows"] == ["Früh", "Spät"]
    plan.ask_row(1)
    until(question, "Nachfrage")
    answer("Löschen")
    assert plan.data["rows"] == ["Früh"]
    plan.ask_column(0)
    asked("„Mo“ löschen?", "Die Spalte wird mit allen Einträgen gelöscht.")
    answer("Löschen")
    assert plan.data["cols"]["labels"] == ["Di"]
    window.select("plan:" + line)
    pause(0.5)
    plan.remove_task(1)
    asked("„Fertig“ löschen?", "Der Meilenstein wird aus dem Plan gelöscht.")
    answer("Abbrechen")
    plan.remove_task(0)
    asked("„Packen“ löschen?", "Die Aufgabe wird aus dem Plan gelöscht.")
    answer("Löschen")
    assert [t["x"] for t in plan.data["tasks"]] == ["Fertig"]
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()

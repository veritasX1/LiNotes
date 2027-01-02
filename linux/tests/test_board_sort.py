"""Karten eines Boards nach Priorität oder Fälligkeit (Karte 2df5d14f), dieselben Fälle wie BoardSortTest unter Android.
Braucht eine Anzeige, erfundene Daten: python3 tests/test_board_sort.py [--shots DIR]"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, visible_texts  # noqa: E402
from linotes import application, model, sync  # noqa: E402

OWN = ["Fenster putzen", "Steuer", "Heizung melden", "Regal", "Arzt anrufen", "Komisch"]
PRIORITY = ["Heizung melden", "Arzt anrufen", "Steuer", "Regal", "Fenster putzen", "Komisch"]
DUE = ["Arzt anrufen", "Regal", "Fenster putzen", "Steuer", "Heizung melden", "Komisch"]


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    board = first.put("board", {"name": "Haushalt"}, notify=False)["id"]
    column, done = (first.put("column", {"board": board, "name": name, "order": n}, notify=False)["id"] for n, name in enumerate(("Offen", "Fertig")))
    for order, (title, priority, due) in enumerate((("Fenster putzen", None, "2027-02-01"), ("Steuer", "mittel", None), ("Heizung melden", "hoch", None),
                                                    ("Regal", "niedrig", "2027-01-05"), ("Arzt anrufen", "hoch", "2027-01-04"), ("Komisch", "xyz", "bald"))):
        first.put("card", {"board": board, "column": column, "title": title, "order": order, "priority": priority, "due": due}, notify=False)
    first.save()
    cards = [c for c in first.objects("card") if c["data"]["board"] == board]
    for sort, wanted in (("", OWN), (None, OWN), ("spaeter", OWN), ("priority", PRIORITY), ("due", DUE)):
        random.shuffle(cards)
        assert [c["data"]["title"] for c in model.sort_cards(cards, sort)] == wanted, sort

    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    pause(1)
    window.select("board:" + board)
    view = window.board_view
    until(lambda: view.get_mapped() and "Regal" in visible_texts(view), "Board offen")
    shown = lambda: [t for t in visible_texts(view) if t in OWN]          # noqa: E731
    stored = lambda: {c["id"]: dict(c["data"]) for c in engine.objects("card")}          # noqa: E731
    before = stored()
    assert shown() == OWN and view.sorts[""].get_active()
    view.sorts["priority"].set_active(True)
    until(lambda: shown() == PRIORITY, "nach Priorität")
    assert engine.get(board)["data"]["sort"] == "priority" and stored() == before
    pause(1)
    shot(window, "board-sortieren")
    view.sort_menu.get_popover().set_autohide(False)         # the invisible screen closes it at once else
    view.sort_menu.popup()
    pause(0.4)
    shot(view.sort_menu.get_popover(), "board-menue")
    view.sort_menu.popdown()
    view.sorts["due"].set_active(True)
    until(lambda: shown() == DUE, "nach Fälligkeit")

    # Dragged inside the column: nothing changes, and why is said. A new card goes to the end of the own order.
    ids = {c["data"]["title"]: c["id"] for c in engine.objects("card") if c["data"]["board"] == board}
    view.move_card(ids["Steuer"], column, 0)
    assert stored() == before and shown() == DUE
    until(lambda: any("Eigene Reihenfolge" in t for t in visible_texts(window)), "Hinweis")
    view.add_card(column, "Neu")
    new = next(c for c in engine.objects("card") if c["data"].get("title") == "Neu")
    assert new["data"]["order"] == 6, new["data"]["order"]
    engine.delete(new["id"])
    # To another column and back: there it is at the end.
    view.move_card(ids["Steuer"], done, 0)
    assert engine.get(ids["Steuer"])["data"]["column"] == done
    view.move_card(ids["Steuer"], column, 0)
    assert engine.get(ids["Steuer"])["data"]["order"] == 6
    # Chosen on another device.
    data = dict(engine.get(board)["data"])
    data.pop("sort")
    engine.put("board", data, None, board)
    until(lambda: shown() == [t for t in OWN if t != "Steuer"] + ["Steuer"], "eigene Reihenfolge")
    assert view.sorts[""].get_active() and "sort" not in engine.get(board)["data"]
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")

"""Card 32d99168: a change by anybody froze an open board for a second, because everything was built and decrypted anew.
The short way must give the same as the long one: engine (rebuild), board and sidebar. Needs a display."""

import os
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from linotes import deleting, kanban, sidebar, sync  # noqa: E402

sync.store_credentials = lambda *args: None
COLUMNS = ("offen", "arbeit", "fertig")


class Window(Gtk.Window):
    def __init__(self, engine):
        super().__init__(default_width=1000, default_height=500)
        self.sync = engine


def texts(widget):
    """Everything readable in a widget, in order."""
    found = []
    if isinstance(widget, Gtk.Popover):
        return found
    if isinstance(widget, (Gtk.Label, Gtk.Entry)):
        found.append(widget.get_label() if isinstance(widget, Gtk.Label) else widget.get_text())
        return found
    child = widget.get_first_child()
    while child is not None:
        found += texts(child)
        child = child.get_next_sibling()
    return found


def engine_with_board():
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    engine.put("board", {"name": "Muster", "dev": True}, object_id="b", notify=False)
    engine.put("board", {"name": "Anderes"}, object_id="x", notify=False)
    for order, column in enumerate(COLUMNS):
        engine.put("column", {"board": "b", "name": column, "order": order}, object_id=column, notify=False)
    engine.put("column", {"board": "x", "name": "Spalte", "order": 0}, object_id="xs", notify=False)
    for number in range(30):
        engine.put("card", {"board": "b", "column": COLUMNS[number % 3], "title": f"Karte {number}", "order": number}, object_id=f"k{number}", notify=False)
    engine.put("card", {"board": "x", "column": "xs", "title": "Fremd"}, object_id="fremd", notify=False)
    return engine


def check_board(engine):
    window = Window(engine)
    view = kanban.BoardView(window)
    window.set_child(view)
    window.present()
    view.show("b")
    context = GLib.MainContext.default()

    def settle():
        """Until nothing scrolls any more: on a busy computer 80 ms were not enough for the focus to move the board."""
        values, end = [], GLib.get_monotonic_time() + 10_000_000
        while GLib.get_monotonic_time() < end and (len(values) < 60 or len(set(values[-50:])) > 1):
            for _ in range(20):
                context.iteration(False)
            GLib.usleep(5000)
            values.append((view.scroller.get_vadjustment().get_value(), view.scroller.get_vadjustment().get_upper()))
        return list(dict.fromkeys(values))
    settle()

    def widgets():
        return {card.card_id: card for _column, card in view.card_widgets()}

    # Only the changed card gets a new widget, the typed text and the scroll position stay.
    view.scroller.get_vadjustment().set_value(120)
    column = next(view.column_widgets())
    column.add_entry.set_text("halb getippt")
    column.add_entry.grab_focus_without_selecting()
    print("Weg bis zur Ruhe (Rollstand, Höhe):", settle())
    place, before = view.scroller.get_vadjustment().get_value(), widgets()
    assert place > 0
    engine.update("k4", notify=False, title="Neuer Titel")
    assert view.affected({"k4"}) and not view.affected({"fremd", "x"})
    view.refresh()
    way = settle()
    after = widgets()
    assert [i for i in before if before[i] is not after[i]] == ["k4"]
    assert column.add_entry.get_text() == "halb getippt" and window.get_focus().is_ancestor(column.add_entry)
    assert view.scroller.get_vadjustment().get_value() == place, (place, way)
    # A moved card and a longer note with the same beginning need no new widget at all.
    engine.update("k4", notify=False, column="arbeit", order=0.5)
    engine.update("k5", notify=False, notes="Wort " * 100)
    view.refresh()
    before = widgets()
    engine.update("k5", notify=False, notes="Wort " * 100 + "Ende")
    engine.update("k4", notify=False, order=99)
    view.refresh()
    assert widgets()["k5"] is before["k5"] and widgets()["k4"] is before["k4"]
    # A deleted card still counts as a change of this board; its widget goes.
    engine.delete("k7", notify=False)
    assert view.affected({"k7"})
    view.refresh()
    assert "k7" not in widgets()

    # Many random changes: the kept board reads exactly like one built from nothing.
    chance = random.Random(7)
    for step in range(120):
        cards = [card["id"] for card in engine.objects("card") if card["data"]["board"] == "b"]
        one = chance.choice(cards)
        what = chance.randrange(9)
        if what == 0:
            engine.update(one, notify=False, title=f"Titel {step}")
        elif what in (1, 2):
            engine.update(one, notify=False, column=chance.choice([c["id"] for c in view.columns()]), order=chance.random() * 30, done_at=1e9 * chance.random())
        elif what == 3:
            engine.update(one, notify=False, due=f"2026-0{chance.randrange(1, 9)}-11", priority=chance.choice(["hoch", "niedrig", None]))
        elif what == 4:
            engine.update(one, notify=False, assignee=chance.choice([None, engine.user_id]), color=chance.choice([None, "rot"]))
        elif what == 5 and len(cards) > 12:
            engine.update(one, notify=False, archived=True)
        elif what == 6:
            engine.put("card", {"board": "b", "column": view.columns()[0]["id"], "title": f"Neu {step}", "order": chance.random() * 30}, notify=False)
        elif what == 7:
            for position, entry in enumerate(chance.sample(view.columns(), len(view.columns()))):
                engine.update(entry["id"], notify=False, order=position)
        else:
            engine.update("b", notify=False, dev=chance.random() < 0.5, colors=chance.choice([{}, {"Erika": "pink"}]))
        view.set_query("titel" if step % 10 == 0 else "")
        view.refresh()
        fresh = kanban.BoardView(window)
        fresh.show("b")
        fresh.set_query(view.query)
        for entry in view.column_widgets():
            entry.add_entry.set_text("")
        assert texts(view.columns_box) == texts(fresh.columns_box), step
        assert [w.get_visible() for _c, w in view.card_widgets()] == [w.get_visible() for _c, w in fresh.card_widgets()], step
        assert view.subtitle.get_label() == fresh.subtitle.get_label()
    # A deleted column goes with its cards; another board starts at the top.
    for card in view.cards("arbeit"):
        engine.delete(card["id"], notify=False)
    engine.delete("arbeit", notify=False)
    view.refresh()
    assert "arbeit" not in [entry.column_id for entry in view.column_widgets()]
    more = view.subtitle.get_label()
    assert " Karten · " in more and not more.startswith("1 "), more
    view.show("x")
    assert list(widgets()) == ["fremd"]
    # One card is "1 Karte": under the board's name and when its column goes.
    asked, real = [], deleting.confirm
    deleting.confirm = lambda _window, _title, text, *_rest: (asked.append(text), Adw.AlertDialog())[1]
    assert view.subtitle.get_label().startswith("1 Karte · "), view.subtitle.get_label()
    view.delete_column("xs")
    deleting.confirm = real
    assert asked == ["Die Spalte und ihre Karte werden endgültig gelöscht."], asked
    window.destroy()


def check_sidebar(engine):
    window = Window(engine)
    bar = sidebar.Sidebar(window)
    bar.refresh()

    def rows():
        result = []
        while (row := bar.list.get_row_at_index(len(result))) is not None:
            result.append(row)
        return result
    bar.select("board:b", emit=False)
    before = rows()
    engine.put("card", {"board": "b", "column": "offen", "title": "Eine mehr"}, notify=False)
    bar.refresh()
    assert all(a is b for a, b in zip(before, rows())) and len(before) == len(rows())
    engine.update("x", notify=False, name="Anders")
    engine.put("note", {"body": [{"t": "title", "x": "Notiz #muster"}]}, notify=False, object_id="n")
    bar.refresh()
    assert [row.key for row, old in zip(rows(), before) if row is not old] == ["board:x"]
    assert bar.selected_key == "board:b" and bar.list.get_selected_row().key == "board:b"
    for name in ("Neues Board", "Noch eins"):
        engine.put("board", {"name": name}, notify=False)
        bar.refresh()
        fresh = sidebar.Sidebar(window)
        fresh.refresh()
        assert texts(bar.list) == texts(fresh.list) and texts(bar.tags_box) == texts(fresh.tags_box) == ["#muster"]


def check_engine(engine):
    """rebuild(ids) = rebuild(), also with local edits waiting, foreign shares and lost objects."""
    remote = engine.state["remote"]
    for change in engine.state["pending"]:
        remote[change["id"]] = dict(engine.pending_as_remote(change), version=1)
    engine.state["pending"].clear()
    share = engine.set_sharing("x", [])
    assert share is None

    def same(ids):
        engine.rebuild(ids)
        short = dict(engine.plain)
        engine.rebuild()
        assert short == engine.plain, ids

    def server(object_id, **fields):
        obj = engine.plain[object_id]
        remote[object_id] = dict(remote[object_id], data=engine.encrypt(dict(obj, data=dict(obj["data"], **fields))), version=2)
    engine.rebuild()
    kept = engine.plain["k2"]
    server("k1", title="Vom Server")
    engine.rebuild({"k1"})
    assert engine.plain["k1"]["data"]["title"] == "Vom Server" and engine.plain["k2"] is kept      # nothing else was touched
    same({"k1"})
    engine.update("k2", notify=False, title="Hier geändert")
    server("k2", title="Dort geändert")
    same({"k2"})
    assert engine.plain["k2"]["data"]["title"] == "Hier geändert"
    remote["k3"] = dict(remote["k3"], deleted=True, data={})
    del remote["k6"]
    same({"k3", "k6", "gibtesnicht"})
    remote["k8"] = dict(remote["k8"], share="unbekannt")          # no key: gone, until the share arrives
    same({"k8"})
    assert engine.get("k8") is None
    engine.state["users"].append({"id": 2, "username": "max", "name": "Max", "identity": sync.e2e.Identity().public})
    share = engine.set_sharing("x", [2])
    same({share, "x", "fremd"})
    assert share in engine.share_keys and engine.get("x")["share"] == share


def check_series(engine):
    """The first change shows at once, a quick series together – and none is lost."""
    heard = []
    engine.listeners = [heard.append]
    context = GLib.MainContext.default()
    for number in range(30):
        engine.emit_from_thread({f"k{number}"})
        GLib.usleep(10000)
        context.iteration(False)
    assert "k0" in heard[0] and "k1" not in heard[0], heard[:1]
    end = GLib.get_monotonic_time() + 600000
    while GLib.get_monotonic_time() < end:
        context.iteration(False)
        GLib.usleep(1000)
    assert set().union(*heard) >= {f"k{number}" for number in range(30)} and len(heard) <= 5, len(heard)


def main():
    Gtk.init()
    engine = engine_with_board()
    check_board(engine)
    check_sidebar(engine)
    engine = engine_with_board()
    check_engine(engine)
    check_series(engine)
    print("ok – Board, Seitenleiste und Abgleich: nur Geändertes")


if __name__ == "__main__":
    main()

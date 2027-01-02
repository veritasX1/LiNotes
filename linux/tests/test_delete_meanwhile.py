"""Ohne Netz gelöscht, anderswo inzwischen geändert: das Geänderte bleibt, auffindbar (Karten e83048c3, 2ef6331f).
Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_delete_meanwhile.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_rejected import bodies, engine, person, text  # noqa: E402
from test_two_devices import settle, two_devices  # noqa: E402

COUNT = [0]


def devices():
    COUNT[0] += 1
    pc, phone = two_devices(f"loesch{COUNT[0]}")
    board = pc.put("board", {"name": "B"}, notify=False)["id"]
    column = pc.put("column", {"board": board, "name": "S", "order": 1}, notify=False)["id"]
    cards = [pc.put("card", {"board": board, "column": column, "title": t, "notes": "", "order": n}, notify=False)["id"] for n, t in enumerate("KL")]
    shopping = pc.put("list", {"name": "Einkauf"}, notify=False)["id"]
    items = [pc.put("item", {"list": shopping, "text": t, "order": n}, notify=False)["id"] for n, t in enumerate(("Brot", "Milch"))]
    note = pc.put("note", text("alt"), notify=False)["id"]
    settle(pc, phone)
    assert phone.get(cards[1]) and phone.get(items[1]) and phone.get(note)
    return pc, phone, {"board": board, "column": column, "card": cards[0], "card2": cards[1], "list": shopping, "item": items[0], "item2": items[1],
                       "note": note}


def alive(e, ids):
    return {name for name, object_id in ids.items() if e.get(object_id)}


def both_orders(gone, change, left):
    """[gone] deleted on the computer (inner ones first, as the window does it), [change] made on the phone. [left]: what stays of [gone]."""
    for first in (0, 1):
        pc, phone, ids = devices()
        for name in gone:
            pc.delete(ids[name], notify=False)
        name, fields = change
        phone.update(ids[name], notify=False, **fields)
        settle(*((phone, pc) if first == 0 else (pc, phone)))
        settle(pc, phone)
        for e in (pc, phone):
            assert alive(e, ids) == set(ids) - set(gone) | set(left), (first, gone, alive(e, ids))
            if name in left:
                assert all(e.get(ids[name])["data"][k] == v for k, v in fields.items()), e.get(ids[name])
            assert not e.state["pending"] and not e.kept_copies and len(e.objects("note")) == (ids["note"] in e.plain and bool(e.get(ids["note"])))
        assert pc.get(ids["board"]) is None or pc.get(ids["board"])["data"]["name"] == "B"


def test_single_ones():
    both_orders(["card"], ("card", {"title": "K neu"}), ["card"])
    both_orders(["item"], ("item", {"text": "Brot, zwei"}), ["item"])
    both_orders(["note"], ("note", text("neu vom Handy")), ["note"])


def test_what_it_lies_in_comes_back_alone():
    both_orders(["card", "card2", "column"], ("card", {"title": "K neu"}), ["card", "column"])
    both_orders(["card", "card2", "column", "board"], ("card", {"title": "K neu"}), ["card", "column", "board"])
    both_orders(["card", "card2", "column", "board"], ("column", {"name": "S neu"}), ["column", "board"])
    both_orders(["item", "item2", "list"], ("item", {"text": "Brot, zwei"}), ["item", "list"])


def test_sorting_is_no_reason():
    """The card was only moved on the phone: the deletion holds."""
    pc, phone, ids = devices()
    for name in ("card", "card2", "column", "board"):
        pc.delete(ids[name], notify=False)
    phone.update(ids["card"], notify=False, order=9, modified=5)
    settle(phone, pc)
    settle(pc, phone)
    for e in (pc, phone):
        assert not {"card", "card2", "column", "board"} & alive(e, ids), alive(e, ids)


def test_nothing_changed():
    pc, phone, ids = devices()
    for name in ("card", "item", "note"):
        pc.delete(ids[name], notify=False)
    settle(pc, phone)
    assert alive(pc, ids) == alive(phone, ids) == set(ids) - {"card", "item", "note"}


def test_new_number_only():
    """Somebody joins the share meanwhile: every object in it gets a new number, nothing new in it."""
    a, b, c = person("loe-a"), person("loe-b"), person("loe-c")
    a.pull_once()
    board = a.put("board", {"name": "B"}, notify=False)["id"]
    card = a.put("card", {"board": board, "title": "K", "notes": ""}, notify=False)["id"]
    a.set_sharing(board, [b.user_id])
    settle(a, b)
    b.delete(card, notify=False)
    a.set_sharing(board, [b.user_id, c.user_id])
    settle(a, c, b)
    settle(a, b, c)
    for e in (a, b, c):
        assert e.get(card) is None and e.get(board)


def test_change_arrives_later():
    """The board went long before the phone's change gets here: the computer brings it back by itself."""
    pc, phone, ids = devices()
    for name in ("card", "card2", "column", "board"):
        pc.delete(ids[name], notify=False)
    settle(pc)
    phone.update(ids["card"], notify=False, title="K neu")
    phone.push_once()
    pc.pull_once()
    assert alive(pc, ids) == set(ids) - {"card2"}, alive(pc, ids)
    settle(pc, phone)
    settle(phone, pc)
    assert alive(phone, ids) == alive(pc, ids) == set(ids) - {"card2"} and not pc.kept_copies and not phone.kept_copies


def test_two_bring_back_the_same():
    """Three devices: two hold a change in the deleted board, both bring it back – one board, no copy."""
    pc, phone, ids = devices()
    for name in ("card", "card2", "column", "board"):
        pc.delete(ids[name], notify=False)
    settle(pc)
    phone.update(ids["card"], notify=False, title="K neu")
    phone.pull_once()               # brings the board back here, not sent yet
    assert phone.get(ids["board"])
    with pc.lock:
        pc.bring_back_around("card", {"board": ids["board"], "column": ids["column"]}, set())
    settle(pc, phone)
    settle(phone, pc)
    for e in (pc, phone):
        assert alive(e, ids) >= {"card", "column", "board"} and "card2" not in alive(e, ids), alive(e, ids)
        assert [b["id"] for b in e.objects("board") if b["data"]["name"] == "B"] == [ids["board"]] and not e.kept_copies


def test_restored_from_the_trash():
    """What the window does after 30 days, here with a stale copy: the note taken out on the phone stays (2ef6331f)."""
    pc, phone, ids = devices()
    pc.update(ids["note"], notify=False, trashed=1.0)
    settle(pc, phone)
    phone.update(ids["note"], notify=False, trashed=None)
    settle(phone)
    pc.delete(ids["note"], notify=False)
    settle(pc, phone)
    for e in (pc, phone):
        assert bodies(e) == ["alt"] and not e.get(ids["note"])["data"].get("trashed")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok", name)

"""Zwei eigene Geräte oder zwei Personen ändern dasselbe ohne Netz: nichts geht verloren (Karte bb77f3d7).
Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_two_devices.py"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_rejected import Net, bodies, engine, person, push, register, text  # noqa: E402
from linotes import api, model  # noqa: E402


def two_devices(name):
    answer, account = register(name)
    first, second = engine(name + "-pc"), engine(name + "-handy")
    first.sign_in("http://test", answer, account)
    second.sign_in("http://test", Net("http://test").login(name, account.auth, "handy"), account)
    return first, second


def settle(*engines):
    for _ in range(3):
        for e in engines:
            push(e)
            e.pull_once()
            push(e)


def test_note_on_two_devices():
    pc, phone = two_devices("greta")
    note = pc.put("note", text("Titel", "alt", "Ende"), notify=False)["id"]
    settle(pc, phone)
    # Different paragraphs: combined.
    pc.update(note, notify=False, **text("Titel am PC", "alt", "Ende"))
    phone.update(note, notify=False, **text("Titel", "alt", "Ende", "vom Handy"))
    settle(phone, pc)
    assert bodies(pc) == bodies(phone) == ["Titel am PC / alt / Ende / vom Handy"], bodies(pc)
    # The same paragraph: both stay.
    pc.update(note, notify=False, **text("Titel", "am PC"))
    phone.update(note, notify=False, **text("Titel", "am Handy"))
    settle(phone, pc)
    assert bodies(pc) == bodies(phone) == ["Titel (Konflikt) / am PC", "Titel / am Handy"], bodies(pc)
    assert pc.kept_copies == ["Titel (Konflikt)"]


def day(e, *more):
    """The note of the day as the window makes it (34ea608b)."""
    now = datetime.datetime(2026, 12, 31, 9, len(more))
    body = model.fill_template(next(b for key, _n, b in model.BUILTIN_TEMPLATES if key == "tagebuch"), now)
    return e.put("note", {"folder": model.default_private_folder(e.user_id), "day": "2026-12-31", "created": now.timestamp(), "modified": now.timestamp(),
                          "body": body + [{"t": "body", "x": x} for x in more]}, None, model.day_id(now.date(), e.user_id), notify=False)["id"]


def test_note_of_the_day_on_two_devices():
    """Both begin the day without a connection: one note, and what was written on either is there."""
    pc, phone = two_devices("karla")
    settle(pc, phone)
    assert day(pc) == day(phone)
    settle(pc, phone)
    assert len(pc.objects("note")) == len(phone.objects("note")) == 1, bodies(pc)
    pc, phone = two_devices("karla2")
    settle(pc, phone)
    day(pc, "am PC"), day(phone, "am Handy", "noch etwas")
    settle(pc, phone)
    for e in (pc, phone):
        assert "am PC" in " ".join(bodies(e)) and "am Handy" in " ".join(bodies(e)), bodies(e)
        assert len([n for n in e.objects("note") if n["data"].get("day")]) == 1, bodies(e)


def test_card_of_two_people():
    a, b = person("hanna"), person("ivo")
    a.pull_once()
    board = a.put("board", {"name": "B"}, notify=False)["id"]
    card = a.put("card", {"board": board, "title": "K", "notes": "Text", "color": None}, notify=False)["id"]
    a.set_sharing(board, [b.user_id])
    settle(a, b)
    a.update(card, notify=False, notes="Text\n[Hanna] ja", color="red")
    b.update(card, notify=False, notes="Text\n[Ivo] nein", title="K2")
    settle(b, a)
    for e in (a, b):
        data = e.get(card)["data"]
        assert (data["title"], data["color"], data["notes"]) == ("K2", "red", "Text\n[Ivo] nein\n[Hanna] ja"), data
        assert len(e.objects("card")) == 1 and not e.objects("note")


def test_answer_got_lost():
    pc, phone = two_devices("jana")
    note = pc.put("note", text("A"), notify=False)["id"]
    settle(pc, phone)
    real = Net.push

    def lost(self, changes, *known):
        real(self, changes)
        raise api.OfflineError()
    for more in (False, True):
        pc.update(note, notify=False, **text("B" + str(more)))
        Net.push = lost
        try:
            pc.push_once()
            raise AssertionError
        except api.OfflineError:
            pass
        finally:
            Net.push = real
        # The program ends here; what was sent is known all the same.
        pc = engine("jana-pc")
        assert pc.restore()
        if more:
            pc.update(note, notify=False, **text("C"))
        settle(pc, phone)
        assert bodies(pc) == bodies(phone) == (["C"] if more else ["BFalse"]), bodies(pc)


def test_new_member_is_no_conflict():
    a, b, c = person("karl"), person("lena"), person("mia")
    a.pull_once()
    board = a.put("board", {"name": "B"}, notify=False)["id"]
    a.set_sharing(board, [b.user_id])
    settle(a, b)
    card = b.put("card", {"board": board, "title": "K", "notes": "x"}, b.get(board)["share"], notify=False)["id"]
    settle(b, a)
    a.pull_once()
    a.set_sharing(board, [b.user_id, c.user_id])   # raises the version of everything inside
    push(a)
    b.update(card, notify=False, notes="y")
    settle(b, a, c)
    assert [e.get(card)["data"]["notes"] for e in (a, b, c)] == ["y"] * 3
    assert not b.objects("note") and not b.kept_copies


def test_moved_and_written():
    """The owner moves a note into a shared folder while their other device writes on."""
    pc, phone = two_devices("nora")
    b = person("otto")
    note = pc.put("note", text("N", "alt"), notify=False)["id"]
    folder = pc.put("folder", {"name": "F"}, notify=False)["id"]
    settle(pc, phone, b)
    pc.pull_once()
    pc.set_sharing(folder, [b.user_id])
    share = pc.get(folder)["share"]
    settle(pc, phone)
    phone.update(note, notify=False, **text("N", "neu"))
    push(phone)
    pc.put("note", dict(pc.get(note)["data"], folder=folder), share, note, notify=False)
    settle(pc, phone, b)
    for e in (pc, phone, b):
        assert e.get(note)["share"] == share and e.get(note)["data"]["body"][1]["x"] == "neu"


def test_open_editor():
    a, b = person("paul"), person("rosa")
    a.pull_once()
    board = a.put("board", {"name": "B"}, notify=False)["id"]
    card = a.put("card", {"board": board, "title": "K", "notes": "Text"}, notify=False)["id"]
    a.set_sharing(board, [b.user_id])
    settle(a, b)
    opened = a.get(card)["data"]      # dialog open at Paul's
    b.update(card, notify=False, notes="Text\n[Rosa] hier")
    settle(b, a)
    a.put_over(card, opened, dict(opened, title="Neu"))
    settle(a, b)
    data = b.get(card)["data"]
    assert (data["title"], data["notes"]) == ("Neu", "Text\n[Rosa] hier")
    before = a.state["pending"], a.get(card)["version"]
    a.put_over(card, opened, dict(opened))    # nothing changed: nothing is sent
    assert (a.state["pending"], a.get(card)["version"]) == before


def test_old_apps_stay_as_they_were():
    pc, phone = two_devices("sven")
    item = pc.put("item", {"text": "A"}, notify=False)["id"]
    settle(pc, phone)
    old = {"id": item, "kind": "item", "share": None, "data": pc.state["remote"][item]["data"], "deleted": False, "base": 0}
    assert pc.api.push([old])["results"][0]["status"] == "ok"
    assert pc.api.push([dict(old, strict=True)])["results"][0]["status"] == "conflict"


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_") and callable(function):
            function()
            print(name, "gut")

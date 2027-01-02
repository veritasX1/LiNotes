"""Bilder und Dateien bleiben beim Teilen und Verschieben lesbar (Karte 8c843b1c).
Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_share_files.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_rejected import Net, person, push, text  # noqa: E402
from linotes import api, model, sync  # noqa: E402

PICTURE = b"erfundenes Bild" * 50


def use(e):
    """The folder for decrypted files belongs to the program, here two of them run in one."""
    sync.CACHE_DIR = e.cache
    return e


def two(first, second):
    result = []
    for name in (first, second):
        e = person(name)
        e.cache = sync.CACHE_DIR
        result.append(e)
    use(result[0]).pull_once()
    return result


def note_with_picture(e, folder=None, share=None):
    reference = use(e).upload_file(PICTURE, share)
    note = e.put("note", dict(text("Mit Bild"), folder=folder), share, notify=False)
    data = dict(note["data"], body=note["data"]["body"] + [{"t": "image", "f": reference}])
    return e.put("note", data, share, note["id"], notify=False)["id"]


def picture(e, note):
    """What this person sees when they open the note: always loaded from the server."""
    use(e).files.forget_all()
    found = use(e).get(note)
    return e.fetch_file(found["data"]["body"][-1]["f"], found["share"]).read_bytes()


def deliver(a, b):
    push(a)
    b.pull_once()


def test_first_share():
    a, b = two("anja", "bodo")
    note = note_with_picture(a)
    push(a)
    a.set_sharing(note, [b.user_id])
    deliver(a, b)
    assert picture(b, note) == PICTURE and picture(a, note) == PICTURE
    # Taken back: private again, the own picture still opens.
    use(a).set_sharing(note, [])
    deliver(a, b)
    assert picture(a, note) == PICTURE and b.get(note) is None


def test_folder_and_moves():
    a, b = two("cora", "dirk")
    folder = a.put("folder", {"name": "Reise"}, notify=False)["id"]
    inside = note_with_picture(a, folder)
    a.set_sharing(folder, [b.user_id])
    deliver(a, b)
    assert picture(b, inside) == PICTURE
    # A folder with a note is moved into the one that has just been shared.
    other = use(a).put("folder", {"name": "Fotos"}, notify=False)["id"]
    second = note_with_picture(a, other)
    a.move_to_folder(other, folder)
    deliver(a, b)
    assert picture(b, second) == PICTURE


def test_a_note_shared_on_its_own_stays_so():
    """b12a85f8: tidying up into an own folder takes nothing away from anyone; where it does, it is said before."""
    a, b = two("wilma", "xaver")
    use(a)
    own = a.put("folder", {"name": "Haushalt"}, notify=False)["id"]
    team = a.put("folder", {"name": "Team"}, notify=False)["id"]
    note = note_with_picture(a)
    a.set_sharing(note, [b.user_id])
    share = a.get(note)["share"]
    assert share and a.share_after_move(a.get(note), own) == share and not a.loses_by_moving(note, own)
    a.change_share([(note, a.share_after_move(a.get(note), own))], {note: {"folder": own}})
    deliver(a, b)
    assert a.get(note)["data"]["folder"] == own and picture(b, note) == PICTURE
    # A folder shared with the same person: nobody loses anything. Shared with nobody of them: asked first.
    a.set_sharing(team, [b.user_id])
    assert not a.loses_by_moving(note, team)
    # The folder itself is shared now: with the one who sees the note already nobody loses it, with somebody else she does.
    assert not a.loses_inside_by_sharing(own, [b.user_id])
    assert a.loses_inside_by_sharing(own, [b.user_id + 1000]) and a.loses_inside_by_sharing(own, [])
    assert not a.loses_inside_by_moving(own, team) and not a.loses_inside_by_moving(own, None)


def test_restored_from_a_deleted_shared_folder():
    """a764007c: private again, and the pictures still open, also after a new start."""
    a, b = two("yvonne", "zacharias")
    folder = use(a).put("folder", {"name": "Reise"}, notify=False)["id"]
    notes = [note_with_picture(a, folder) for _ in range(3)]
    a.set_sharing(folder, [b.user_id])
    a.set_sharing(notes[1], [b.user_id])          # nothing changes: shared with exactly them already
    alone = note_with_picture(use(a), folder, a.get(folder)["share"])
    for note in notes + [alone]:
        a.update(note, notify=False, trashed=1.0)
    a.delete(folder, notify=False)
    deliver(a, b)
    home = "Meine Notizen"
    use(a).put("folder", {"name": home}, None, model.default_private_folder(a.user_id), notify=False)
    Net.fail = {"/api/files": api.OfflineError("weg")}
    try:
        use(a).files.forget_all()
        a.restore_note(notes[0])
        raise AssertionError("ohne Verbindung wiederhergestellt")
    except api.OfflineError:
        pass
    finally:
        Net.fail = {}
    assert a.get(notes[0])["data"].get("trashed") and a.get(notes[0])["share"]
    for note in notes:
        assert use(a).restore_note(note) == home
        found = a.get(note)
        assert found["share"] is None and "trashed" not in found["data"] and found["data"]["folder"] == model.default_private_folder(a.user_id)
    deliver(a, b)
    for note in notes:
        assert picture(a, note) == PICTURE and b.get(note) is None
    # With its folder still there: back to where it was, and nothing else.
    other = use(a).put("folder", {"name": "Fotos"}, notify=False)["id"]
    plain = a.put("note", dict(text("Da"), folder=other, trashed=1.0), notify=False)["id"]
    assert a.restore_note(plain) is None and "trashed" not in a.get(plain)["data"] and a.get(plain)["data"]["folder"] == other
    # Shared on its own: it stays shared, also out of a folder that is gone.
    solo = note_with_picture(a, other)
    a.set_sharing(solo, [b.user_id])
    a.update(solo, notify=False, trashed=1.0)
    a.delete(other, notify=False)
    assert use(a).restore_note(solo) == home and a.get(solo)["share"]
    deliver(a, b)
    assert picture(b, solo) == PICTURE and not b.get(solo)["data"].get("trashed")


def test_picture_right_after_sharing():
    a, b = two("emil", "fria")
    note = a.put("note", text("leer"), notify=False)["id"]
    a.set_sharing(note, [b.user_id])
    # Nothing has been sent yet: the server does not know the share.
    share = a.get(note)["share"]
    reference = use(a).upload_file(PICTURE, share)
    a.update(note, notify=False, body=[{"t": "image", "f": reference}])
    deliver(a, b)
    assert picture(b, note) == PICTURE


def test_cannot_be_transferred():
    a, b = two("gina", "hugo")
    folder = a.put("folder", {"name": "Reise"}, notify=False)["id"]
    notes = [note_with_picture(a, folder) for _ in range(2)]
    push(a)
    for error in (api.OfflineError("weg"), api.ApiError(507, "quota")):
        Net.fail = {"/api/files": error}
        try:
            a.set_sharing(folder, [b.user_id])
            raise AssertionError("ohne Hinweis geteilt")
        except api.ApiError as told:
            assert told is error
        finally:
            Net.fail = {}
        deliver(a, b)
        # All or nothing: nothing has moved, the other person sees nothing, the own picture opens.
        assert [a.get(i)["share"] for i in [folder] + notes] == [None] * 3
        assert not b.objects("folder") and not b.objects("note")
        assert picture(a, notes[0]) == PICTURE
    a.set_sharing(folder, [b.user_id])
    deliver(a, b)
    assert picture(b, notes[1]) == PICTURE


def test_lost_file_does_not_block():
    a, b = two("ines", "jost")
    note = note_with_picture(a)
    blocks = a.get(note)["data"]["body"]
    a.update(note, notify=False, body=blocks[:1] + [{"t": "image", "f": "0" * 32 + ":weg"}] + blocks[1:])
    push(a)
    a.set_sharing(note, [b.user_id])
    deliver(a, b)
    assert picture(b, note) == PICTURE and len(b.get(note)["data"]["body"]) == 3


def test_typed_meanwhile():
    """What is written while the pictures are on their way is kept."""
    a, b = two("kira", "lars")
    note = note_with_picture(a)
    push(a)
    real = Net.upload

    def slow(self, *args, **kw):
        Net.upload = real
        done = real(self, *args, **kw)
        blocks = a.get(note)["data"]["body"]
        a.update(note, notify=False, body=[{"t": "body", "x": "gerade getippt"}] + blocks)
        return done
    Net.upload = slow
    try:
        a.set_sharing(note, [b.user_id])
    finally:
        Net.upload = real
    deliver(a, b)
    assert b.get(note)["data"]["body"][0]["x"] == "gerade getippt" and picture(b, note) == PICTURE


def test_left_behind_by_earlier_versions():
    a, b = two("maja", "nils")
    note = note_with_picture(a)
    push(a)
    old = a.get(note)["data"]["body"][-1]["f"]
    a.set_sharing(note, [b.user_id])
    fine = note_with_picture(a, share=a.get(note)["share"])
    untouched = a.get(fine)["data"]["body"][-1]["f"]
    # What 2.3.3 wrote: shared, but the picture is still the private one.
    data = a.get(note)["data"]
    a.update(note, notify=False, body=data["body"][:-1] + [{"t": "image", "f": old}])
    deliver(a, b)
    try:
        picture(b, note)
        raise AssertionError("das Bild war lesbar")
    except api.ApiError:
        pass
    Net.fail = {"/api/files": api.OfflineError("weg")}
    use(a).repair_files()
    Net.fail = {}
    assert not a.state.get("files_checked"), "später noch einmal"
    a.repair_files()
    assert a.state["files_checked"]
    deliver(a, b)
    assert picture(b, note) == PICTURE and picture(a, note) == PICTURE
    assert a.get(fine)["data"]["body"][-1]["f"] == untouched


def test_quitting_sends():
    a, _b = two("olga", "paul")
    push(a)
    a.put("note", text("zuletzt"), notify=False)
    a.send_last()
    assert not a.next_batch()


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("ok  ", name)
            except Exception as error:
                failed += 1
                print("ROT ", name, type(error).__name__, error)
    sys.exit(1 if failed else 0)

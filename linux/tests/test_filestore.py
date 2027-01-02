"""Anhänge auf dem Computer (Karte 3f968267): auf der Platte nur verschlüsselt, lesbar nur im Laufzeitordner.
Ohne Fenster, eigener Ordner, erfundene Dateien: python3 tests/test_filestore.py"""

import atexit
import errno
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

OWN = tempfile.mkdtemp(prefix="linotes-eigen-")          # never the real folders or the real keyring; everything is in here
atexit.register(shutil.rmtree, OWN, True)
for name in ("DATA", "CACHE", "CONFIG"):
    os.environ[f"XDG_{name}_HOME"] = os.path.join(OWN, name)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from linotes import e2e, filestore, sync  # noqa: E402
from linotes.sync import new_id  # noqa: E402

sync.store_credentials = sync.load_credentials = sync.clear_credentials = lambda *_args: (None, None)
assert str(sync.DATA_DIR).startswith(OWN) and str(sync.CACHE_DIR).startswith(OWN)

WORD = b"MERKWORT-4711 "


class Place:

    def __init__(self):
        root = Path(tempfile.mkdtemp(prefix="linotes-vorrat-", dir=OWN))
        self.cache, self.memory, self.key = root / "platte", root / "speicher", e2e.new_key()
        self.cache.mkdir()
        self.store = self.program()

    def program(self):
        return filestore.FileStore(lambda: self.cache, lambda: self.memory, lambda: self.key)

    def readable(self, where):
        return sorted(p.name for p in where.rglob("*") if p.is_file() and WORD in p.read_bytes()) if where.exists() else []

    def before(self, **files):
        """As version 2.3 left it."""
        (self.cache / "files").mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (self.cache / "files" / name).write_bytes(content)


def never():
    raise AssertionError("nicht noch einmal laden")


def test_only_encrypted_on_disk():
    p = Place()
    path = p.store.get("bild", lambda: WORD * 9)
    assert path.read_bytes() == WORD * 9 and p.readable(p.cache) == [] and p.readable(p.memory) == ["bild"]
    assert (path.stat().st_mode & 0o77, p.memory.stat().st_mode & 0o77) == (0, 0)
    p.store.put("neu", WORD)
    p.store.forget_shown()
    assert p.readable(p.memory) == [] == p.readable(p.cache)
    # Without the network it is still there.
    assert p.program().get("bild", never).read_bytes() == WORD * 9 and p.store.get("neu", never).read_bytes() == WORD


def test_another_account():
    p = Place()
    p.store.put("bild", WORD)
    p.store.forget_shown()
    p.key = e2e.new_key()
    assert p.store.get("bild", lambda: b"vom Server").read_bytes() == b"vom Server"


def test_opened_and_given_away():
    p = Place()
    shown = p.store.put("bild", WORD)
    copy = p.store.opened(shown, "../../Rechnung.txt")
    assert copy.name == "Rechnung.txt" and p.memory in copy.parents
    given = p.store.give_away(copy)
    p.store.close(copy)
    assert not copy.exists() and given.read_bytes() == WORD and given.name == "Rechnung.txt"
    given.write_bytes(b"von der anderen App")          # does not reach what is kept
    p.store.forget_shown()
    assert given.exists() and p.store.get("bild", never).read_bytes() == WORD
    elsewhere = p.cache / "handbuch.pdf"
    elsewhere.write_bytes(b"x")
    assert p.store.give_away(elsewhere) == elsewhere
    p.store.close(elsewhere)
    assert elsewhere.exists()


def test_signed_out():
    p = Place()
    p.before(alt=WORD)
    (p.cache / "open").mkdir()
    (p.cache / "open" / "x").write_bytes(WORD)
    p.store.give_away(p.store.opened(p.store.put("bild", WORD), "a"))
    p.store.forget_all()
    assert p.readable(p.cache) == [] == p.readable(p.memory) and not (p.cache / "vorrat").exists()


def test_from_before():
    p = Place()
    p.before(a=WORD, b=WORD * 50, **{"c.preview.png": WORD})
    # Shown before it was its turn.
    assert p.store.get("a", never).read_bytes() == WORD
    assert p.store.move_old() == 0 and not (p.cache / "files").exists() and p.readable(p.cache) == []
    p.store.forget_shown()
    assert p.store.get("b", never).read_bytes() == WORD * 50 and not (p.cache / "vorrat" / "c.preview.png").exists()
    assert p.store.move_old() == 0


def failing(store, wrong):
    """The disk does something else for the first [wrong] files."""
    real, count = store._write, [0]

    def write(path, content, sync=False):
        if store.disk in path.parents:
            count[0] += 1
            if count[0] <= wrong[0]:
                if wrong[1] == "voll":
                    raise OSError(errno.ENOSPC, "voll")
                content = content[:-1] + b"?"
        real(path, content, sync)
    store._write = write


def test_disk_full_or_broken():
    for kind in ("voll", "kaputt"):
        p = Place()
        p.before(a=WORD, b=WORD * 2, c=WORD * 3)
        failing(p.store, (1, kind))
        assert p.store.move_old() == 1, kind
        assert p.readable(p.cache) == ["a"], kind          # that one stays as it was, the others are done
        assert p.program().move_old() == 0 and p.readable(p.cache) == []
        assert p.store.get("a", never).read_bytes() == WORD
    # Loading with a full disk still shows the picture.
    p = Place()
    failing(p.store, (1, "voll"))
    assert p.store.get("a", lambda: WORD).read_bytes() == WORD


def test_stopped_in_the_middle():
    p = Place()
    p.before(a=WORD, b=WORD * 2, c=WORD * 3)
    calls = []
    p.store.move_old(lambda: calls.append(1) or len(calls) > 1)
    assert p.readable(p.cache) == ["b", "c"]
    assert p.program().move_old() == 0 and p.readable(p.cache) == []
    # Written, but the readable one was not gone yet.
    p.before(a=WORD)
    assert p.program().move_old() == 0 and p.readable(p.cache) == [] and p.store.get("a", never).read_bytes() == WORD


def test_begun_and_never_finished():
    """LiNotes ended while it wrote (eb29db70)."""
    p = Place()
    p.store.put("fertig", WORD)
    p.before(a=WORD)
    old, stuck, fresh = (p.cache / "vorrat" / f".neu-{name}" for name in ("alt", "klemmt", "eben"))
    old.write_bytes(b"halb")
    fresh.write_bytes(b"halb")
    stuck.mkdir()          # cannot be removed as a file: the rest goes on
    for path in (old, stuck):
        os.utime(path, (time.time() - 7200,) * 2)
    assert p.program().move_old() == 0
    assert sorted(f.name for f in (p.cache / "vorrat").iterdir()) == [".neu-eben", ".neu-klemmt", "a", "fertig"]
    p.store.forget_shown()
    assert p.program().get("fertig", never).read_bytes() == p.program().get("a", never).read_bytes() == WORD


def test_without_the_key_nothing_is_touched():
    p = Place()
    p.before(a=WORD)
    p.key = None
    p.store.move_old()
    assert p.readable(p.cache) == ["a"]


def test_shows_pictures_meanwhile():
    p = Place()
    p.before(**{f"n{n}": WORD * 200000 for n in range(12)})          # 2.8 MB each
    worker = threading.Thread(target=p.store.move_old)
    worker.start()
    longest = 0
    for n in range(11, -1, -1):
        began = time.monotonic()
        assert len(p.store.get(f"n{n}", never).read_bytes()) == len(WORD) * 200000
        longest = max(longest, time.monotonic() - began)
    worker.join()
    assert longest < 2 and p.readable(p.cache) == [], longest


def test_room():
    p = Place()
    was, filestore.ROOM = filestore.ROOM, 1000
    try:
        for n in range(6):
            path = p.store.put(f"n{n}", bytes(300))
            os.utime(path, (time.time() - 1000 + n,) * 2)
        assert len(list((p.memory / "files").iterdir())) == 3 and p.store.get("n0", never).stat().st_size == 300
        for n in range(6, 12):          # just used: stays
            p.store.put(f"n{n}", bytes(300))
        assert all((p.memory / "files" / f"n{n}").exists() for n in range(6, 12))
    finally:
        filestore.ROOM = was


def test_only_names_of_files():
    p = Place()
    root = p.cache.parent
    there = root / "anderswo"
    there.mkdir()
    (there / "da.txt").write_bytes(b"bleibt")
    wrong = [str(there / "neu.txt"), "../anderswo/neu.txt", "../../anderswo/neu.txt", "a/../../../anderswo/neu.txt", str(there / "da.txt"), "..", ".", "",
             ".versteckt", "a/b", "a\\b", "a\0b", "a\nb", "a\n", "a b", "%2e%2e", "ä", "a.txt", "~", "x" * 65, None, 7, ["a"]]
    before = sorted(str(f) for f in root.rglob("*"))
    for name in wrong:
        for ask in (lambda n=name: p.store.get(n, lambda: WORD), lambda n=name: p.store.put(n, WORD)):
            try:
                ask()
            except e2e.CryptoError:
                continue
            raise AssertionError(name)
    assert sorted(str(f) for f in root.rglob("*")) == before and (there / "da.txt").read_bytes() == b"bleibt"
    for name in (new_id(), "local", "0" * 32, "Foto-1_2"):
        assert p.store.get(name, lambda: WORD).read_bytes() == WORD, name
        assert p.store.get(name, never).read_bytes() == WORD, name


def test_no_link_leads_out():
    p = Place()
    aim = p.cache.parent / "fremd.txt"
    aim.write_bytes(b"bleibt")
    for folder in (p.store.shown, p.store.disk, p.store.old):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "kette").symlink_to(aim)
        for ask in (lambda: p.store.get("kette", lambda: WORD), lambda: p.store.put("kette", WORD)):
            try:
                assert aim not in (path := ask()).parents and path.read_bytes() == WORD and not path.is_symlink()
            except e2e.CryptoError:
                pass
        assert aim.read_bytes() == b"bleibt", folder
        for place in (p.store.shown, p.store.disk, p.store.old):
            (place / "kette").unlink(missing_ok=True)


def test_what_it_is_called():
    for name, called in {"Foto.jpg": "Foto.jpg", "../../x.pdf": "x.pdf", "/etc/passwd": "passwd", "..": "Datei", ".": "Datei", "": "Datei", None: "Datei", 7: "Datei",
                         "a/": "Datei", "a\\b.txt": "b.txt", "a\0b\n.txt": "ab.txt", "Ausflug Zoo – Elternbrief.pdf": "Ausflug Zoo – Elternbrief.pdf"}.items():
        assert filestore.title_of(name) == called, (name, filestore.title_of(name))
    long = filestore.title_of("ä" * 300 + ".pdf")
    assert long.endswith("ä.pdf") and len(long.encode()) <= 200
    p = Place()
    path = p.store.put("bild", WORD)
    copy = p.store.opened(path, "../../../x.pdf")
    assert copy.name == "x.pdf" and copy.parent.parent == p.memory / "open" and copy.read_bytes() == WORD


def test_old_files_whatever_they_are_called():
    """What lies in the folder from before is encrypted as always, and asked for by its name only if it has a proper one."""
    p = Place()
    p.before(**{"a" * 32: WORD, "Foto 1.jpg": WORD})
    assert p.store.move_old() == 0 and p.readable(p.cache) == [] and p.store.get("a" * 32, never).read_bytes() == WORD
    assert sorted(f.name for f in p.store.disk.iterdir()) == ["Foto 1.jpg", "a" * 32]


def test_what_a_note_names():
    """The same on the way from a note: nothing is asked from the server either."""
    from linotes.sync import SyncEngine
    engine = SyncEngine.__new__(SyncEngine)
    engine.files = Place().store
    for reference in ("1:../x", "1:/x", "../x", "a/b:c", "../../notes:c", "a?b:c", "1:x:y", "local:../x", ":x", "", ":"):
        try:
            engine.fetch_file(reference)
        except e2e.CryptoError:
            continue
        raise AssertionError(reference)


def test_what_the_server_is_asked():
    """Only for identifiers LiNotes makes; anything else is a file that is not there, and holds nothing up."""
    from linotes import api
    server, asked = api.Api("https://example.org"), []
    server.request = lambda method, path, *_args, **_named: asked.append(path) or {"id": "neu"}
    wrong = ["../objects/x", "a/b", "a?x=1", "a#b", "a b", "a\r\nX: y", "..", ".", "", "ä", "a" * 65, "a%2fb", "a\n", None, 7]
    for name in wrong:
        try:
            server.download(name)
        except api.ApiError as error:
            assert error.status == 404, name
        else:
            raise AssertionError(name)
    for share in ("../x", 'a"b', "a\r\n\r\nb", "a" * 65):
        try:
            server.upload(b"x", share)
        except api.ApiError as error:
            assert error.status == 400, share
        else:
            raise AssertionError(share)
    assert asked == []
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    engine.api, engine.share_keys = server, {"s1": b"k" * 32}
    for name in wrong[:-2]:
        assert engine.left_behind(f"{name}:x", "s1") is None, name
    assert asked == []
    for name in ("", ".", ".."):
        try:
            server.get_object(name)
        except api.ApiError as error:
            assert error.status == 404, name
        else:
            raise AssertionError(name)
    assert asked == []
    server.download("0a" * 16), server.upload(b"x", "0b" * 16), server.upload(b"x", None)
    server.get_object("vault-3"), server.get_object("../files/x?y")
    assert asked == ["/api/files/" + "0a" * 16, "/api/files", "/api/files", "/api/objects/vault-3", "/api/objects/..%2Ffiles%2Fx%3Fy"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)

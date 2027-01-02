"""Eine beschädigte lokale Datei wird beiseitegelegt, die vorige Fassung geöffnet (Karte a8302e6f).
Läuft ohne Server und ohne Fenster: python3 tests/test_state_file.py"""

import atexit
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
atexit.register(shutil.rmtree, TMP, True)
os.environ["XDG_DATA_HOME"] = os.path.join(TMP, "data")
os.environ["XDG_CACHE_HOME"] = os.path.join(TMP, "cache")
sys.path.insert(0, os.path.dirname(HERE))

from linotes import sync  # noqa: E402

KEYS = {}
sync.store_credentials = lambda server, username, token, secret: KEYS.update(one=(token or "t", secret))
sync.load_credentials = lambda *args: KEYS.get("one", (None, None))
sync.clear_credentials = lambda *args: KEYS.clear()


def damaged():
    return sorted(sync.DATA_DIR.glob("state-v2*.damaged-*.json"))


def titles(engine):
    return sorted(note["data"]["body"][0]["x"] for note in engine.objects("note"))


def fresh():
    engine = sync.SyncEngine()
    engine.start_local("Test")
    for text in ("Eins", "Zwei"):
        engine.put("note", {"body": [{"t": "p", "x": text}]}, notify=False)
        engine.save()
    engine.save_timer.cancel()
    return engine


def test_previous_version():
    for content in (b"", b'{"server": "", "rem', b"[]", b'{"pending": 7}', b'{"remote": {"a": 7}}', b'{"pending": ["a"]}', b"\xff\xfe\x00"):
        engine = fresh()
        engine.path.write_bytes(content)
        again = sync.SyncEngine()
        assert again.load_problem == "previous", content
        assert again.restore() and "Eins" in titles(again), content
        assert again.state["pending"], content
        # The damaged file is kept, also after the next save.
        again.save()
        assert [path.read_bytes() for path in damaged()] == [content]
        assert sync.SyncEngine().load_problem is None
        again.sign_out()


def test_both_damaged():
    engine = fresh()
    engine.path.write_bytes(b"x")
    engine.previous_path.write_bytes(b"y")
    again = sync.SyncEngine()
    assert again.load_problem == "lost" and not again.restore()
    assert sorted(path.read_bytes() for path in damaged()) == [b"x", b"y"]
    again.sign_out()


def test_missing_and_first_start():
    engine = fresh()
    engine.path.unlink()
    again = sync.SyncEngine()
    assert again.load_problem is None and again.restore() and "Eins" in titles(again)
    again.sign_out()
    engine.path.unlink()
    assert sync.SyncEngine().load_problem is None


def test_sign_out_leaves_nothing():
    engine = fresh()
    assert engine.previous_path.exists()
    (sync.DATA_DIR / "state-v2.damaged-20260101-000000-abcd.json").write_text("x")
    engine.sign_out()
    assert not engine.previous_path.exists() and not damaged()
    assert '"remote":{}' in engine.path.read_text()


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(name, "gut")

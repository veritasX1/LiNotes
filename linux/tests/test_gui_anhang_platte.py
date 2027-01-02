"""Anhänge im echten Fenster (Karte 3f968267): was angezeigt, geöffnet, gesperrt oder beendet wurde, liegt nirgends lesbar auf
der Platte. Erfundene Merkwörter, eigener Ordner: python3 tests/test_gui_anhang_platte.py"""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, TMP, Gio, pause, until  # noqa: E402
from linotes import application, model, sync, vault  # noqa: E402

WORD = b"MERKWORT-4711 in einem erfundenen Anhang"
OLD = b"MERKWORT-0815 aus Version 2.3"


def on_disk():
    """Every file of this profile in which a word can be read."""
    return sorted(str(p.relative_to(TMP)) for p in Path(TMP).rglob("*") if p.is_file() and any(w in p.read_bytes() for w in (WORD, OLD)))


def in_memory():
    return sorted(p.name for p in sync.memory_dir().rglob("*") if p.is_file() and WORD in p.read_bytes())


def main():
    assert not str(sync.memory_dir()).startswith(str(TMP)), "der Laufzeitordner liegt hier getrennt"
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    folder = model.default_private_folder(first.user_id)
    plain, secret = first.upload_file(WORD), first.upload_file(WORD + b" geheim")
    body = lambda title, ref: [{"t": "title", "x": title}, {"t": "file", "f": ref, "n": "Rechnung.txt", "m": "text/plain", "b": 40}]          # noqa: E731
    data, key = vault.create_vault("passwort-test", "")
    first.put("vault", data, None, f"vault-{first.user_id}", notify=False)
    note = first.put("note", {"folder": folder, "created": 5, "modified": 5, "body": body("Offen", plain)}, notify=False)["id"]
    locked = first.put("note", {"folder": folder, "created": 4, "modified": 4, "title": "Gesperrt", "enc": vault.seal(key, {"body": body("Gesperrt", secret)})}, notify=False)["id"]
    first.save()
    # As 2.3 left it. The search does find such files.
    (sync.CACHE_DIR / "files").mkdir()
    (sync.CACHE_DIR / "files" / "alt").write_bytes(OLD)
    (sync.CACHE_DIR / "open" / "x").mkdir(parents=True)
    (sync.CACHE_DIR / "open" / "x" / "Rechnung.txt").write_bytes(WORD)
    assert len(on_disk()) == 2

    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    until(lambda: not on_disk(), "umgestellt")
    assert (sync.CACHE_DIR / "vorrat" / "alt").exists()
    pause(1)
    window.open_note(note)
    window.open_attachment(engine.get(note)["data"]["body"][1], None)
    until(lambda: window.looks, "Vorschau")
    look = window.looks[0]
    assert look.path.read_bytes() == WORD and look.path.name == "Rechnung.txt" and on_disk() == []
    given = Path(look.outside().get_path())
    look.force_close()
    until(lambda: not window.looks, "zu")
    assert not look.path.exists() and given.read_bytes() == WORD
    given.unlink()

    # A locked note: open while unlocked, gone when it is locked.
    window.vault_key = key
    window.open_note(locked)
    pause(0.5)
    block = window.note_body(engine.get(locked))[1]
    window.note_pane.editor.emit("open-file", block)
    until(lambda: window.looks, "Vorschau gesperrt")
    assert window.looks[0].locked and in_memory()
    window.lock_all()
    until(lambda: not window.looks, "mit gesperrt")
    pause(0.3)
    assert in_memory() == [] == on_disk()

    # Left open at the end, and after a crash.
    window.open_note(note)
    window.open_attachment(engine.get(note)["data"]["body"][1], None)
    until(lambda: window.looks, "Vorschau noch einmal")
    assert in_memory()
    engine.files.forget_shown()          # what do_shutdown and the next start do
    assert in_memory() == [] == on_disk()
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")

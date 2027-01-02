"""Card 900036dc: a click on a picture opens it in the quick look, a click on a recording plays or
pauses it inside the note – a voice message bubble like in Apple's Messages with the recording's
waveform (a click on it jumps there) – and the cursor stays where it was."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from linotes import audio  # noqa: E402
from linotes.editor import NoteEditor  # noqa: E402


def settle(seconds):
    context = GLib.MainContext.default()
    end = time.time() + seconds
    while time.time() < end:
        context.iteration(False)
        time.sleep(0.01)


def click(widget):
    for controller in widget.observe_controllers():
        if isinstance(controller, Gtk.GestureClick) and controller.get_button() in (0, 1):
            controller.emit("released", 1, 5.0, 5.0)
            return
    raise AssertionError("kein Klick")


def main():
    # Title and date line like Apple's (same rules as AudioNotes.label on Android).
    assert audio.recording_label({"n": "Aufnahme 2026-10-04 14-22.ogg", "d": 7.4}) == ("Aufnahme", "4. Okt. 2026, 14:22 · 0:07")
    assert audio.recording_label({"n": "Interview.m4a", "d": 65}) == ("Interview", "1:05")
    assert audio.recording_label({"n": "Aufnahme 2026-13-04 14-22.ogg"}) == ("Aufnahme 2026-13-04 14-22", "")
    assert audio.recording_label({}) == ("Audioaufnahme", "")

    # Waveform bars (same cases as ObjectTapTest.peaks on Android).
    assert audio.peaks([], 4) == [0.08] * 4
    assert audio.peaks([0, 0, 0, 0, 0, 0, 0, 0], 4) == [0.08] * 4
    assert audio.peaks([100, -400, 0, 0, 25, 1, -100, 50], 4) == [1.0, 0.08, 0.25, 0.5]
    assert audio.peaks([7, -9, 3], 5) == [0.882, 0.882, 1.0, 1.0, 0.577]

    folder = Path(tempfile.mkdtemp())
    # A recording with a pause in the middle: the waveform shows it.
    import struct
    import wave as wavefile
    rate = 8000
    with wavefile.open(str(folder / "pause.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        loud = struct.pack("<16h", *([12000] * 8 + [-12000] * 8)) * (rate // 16)  # 500 Hz, one second
        handle.writeframes(loud + bytes(4 * rate) + loud)
    bars = audio.waveform(folder / "pause.wav", 12)
    assert bars[0] > 0.9 and bars[-1] > 0.9 and max(bars[5:7]) == 0.08, bars
    sound = folder / "ton.ogg"
    subprocess.run(["gst-launch-1.0", "-q", "audiotestsrc", "num-buffers=1500", "!", "audioconvert", "!", "opusenc", "!", "oggmux",
                    "!", "filesink", f"location={sound}"], check=True)
    editor = NoteEditor()
    editor.image_loader = lambda file_id: sound
    blocks = [{"t": "title", "x": "Urlaub"}, {"t": "body", "x": "Text davor"}, {"t": "image", "f": "srv1:bild"},
              {"t": "file", "f": "srv1:ton", "n": "Aufnahme 2026-10-04 14-22.ogg", "m": "audio/ogg", "b": 1000, "d": 30.0},
              {"t": "body", "x": "Text danach"}]
    editor.load_blocks(blocks)
    window = Gtk.Window(child=editor)
    window.present()
    settle(0.3)
    buffer = editor.get_buffer()
    buffer.place_cursor(buffer.get_iter_at_offset(3))

    opened = []
    editor.connect("open-file", lambda _editor, block: opened.append(block))
    picture = next(entry["picture"] for entry in editor.anchors.values() if "file" in entry)
    click(picture)
    assert opened and opened[0]["f"] == "srv1:bild" and opened[0]["m"].startswith("image/"), opened

    entry = next(entry for entry in editor.anchors.values() if "player" in entry)
    _toggle, show = entry["player"]
    click(entry["picture"])
    settle(1.0)
    assert editor.player.on_state is show and not editor.player.paused, "spielt nicht"
    editor.player.seek(15)
    settle(0.4)
    assert editor.player.position() >= 14.5, editor.player.position()
    click(entry["picture"])  # the card again: pause
    assert editor.player.paused
    editor.player.seek(2.0)
    settle(0.3)
    assert 1.5 <= editor.player.position() <= 3.0, editor.player.position()
    assert buffer.get_iter_at_mark(buffer.get_insert()).get_offset() == 3, "Cursor ist gesprungen"
    editor.player.stop()
    assert editor.player.on_state is None

    # Attached, so without a length of its own (card 4be97e39): read from the sound and shown, the note stays as it is.
    def label_of(shown):
        found, todo = [], [shown]
        while todo:
            widget = todo.pop()
            found += [widget] if isinstance(widget, Gtk.Label) and widget.has_css_class("audio-bubble-time") else []
            child = widget.get_first_child()
            while child is not None:
                todo.append(child)
                child = child.get_next_sibling()
        return found[0].get_label()
    real, editor.image_loader = editor.image_loader, lambda file_id: folder / ("kaputt.ogg" if file_id == "srv1:kaputt" else "pause.wav")
    (folder / "kaputt.ogg").write_bytes(b"kein Ton")
    attached = [{"t": "title", "x": "Angehängt"}, {"t": "file", "f": "srv1:alt", "n": "alt.wav", "m": "audio/x-wav", "b": 9},
                {"t": "file", "f": "srv1:kaputt", "n": "kaputt.ogg", "m": "audio/ogg", "b": 8}]
    for _again in range(2):          # opened once more: known already
        editor.load_blocks(attached)
        settle(1.5)
        shown = [label_of(entry["picture"]) for entry in editor.anchors.values() if "player" in entry]
        assert sorted(shown) == ["", "0:04"], shown
    _toggle, show = next(entry["player"] for entry in editor.anchors.values() if "player" in entry and label_of(entry["picture"]))
    played = next(entry["picture"] for entry in editor.anchors.values() if "player" in entry and label_of(entry["picture"]))
    click(played)
    settle(1.2)
    assert editor.player.on_state is show and label_of(played) in ("0:02", "0:03"), label_of(played)
    editor.player.stop()
    settle(0.2)
    assert label_of(played) == "0:04", label_of(played)
    assert [{k: v for k, v in b.items() if v is not None} for b in editor.to_blocks()] == attached, editor.to_blocks()
    editor.image_loader = real
    editor.load_blocks(blocks)
    assert [{k: v for k, v in b.items() if v is not None} for b in editor.to_blocks()] == blocks, editor.to_blocks()
    window.destroy()
    print("ok – Bilder und Aufnahmen antippen")


if __name__ == "__main__":
    main()

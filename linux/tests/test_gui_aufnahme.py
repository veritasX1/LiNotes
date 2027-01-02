"""Aufnehmen neben der Notiz (Karte 9225bb97), mit einem künstlichen Ton, nie mit dem Mikrofon:
python3 tests/test_gui_aufnahme.py [--shots DIR]"""

import array
import math
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, visible_texts, widgets  # noqa: E402
from linotes import application, audio, model, recording, sync  # noqa: E402

TONE = "audiotestsrc is-live=true volume=0.4 freq={}"
recording.SOURCE = TONE.format(300)


def heard(path):
    """The sound of a file at 8000 Hz."""
    from gi.repository import Gst
    pipeline = Gst.parse_launch("filesrc name=source ! oggdemux ! opusdec ! audioconvert ! audioresample ! audio/x-raw,format=S16LE,channels=1,rate=8000 ! appsink name=sink sync=false")
    pipeline.get_by_name("source").set_property("location", str(path))
    pipeline.set_state(Gst.State.PLAYING)
    sound = bytearray()
    while (sample := pipeline.get_by_name("sink").emit("try-pull-sample", 3 * Gst.SECOND)) is not None:
        buffer = sample.get_buffer()
        sound += buffer.extract_dup(0, buffer.get_size())
    pipeline.set_state(Gst.State.NULL)
    return array.array("h", bytes(sound))


def pitch(sound, second):
    part = sound[int(second * 8000):int(second * 8000) + 1600]
    return sum(1 for a, b in zip(part, part[1:]) if a < 0 <= b) * 5


def pieces():
    """Three pieces with three tones: nothing lost, nothing mixed up."""
    audio.ensure_gst()
    from gi.repository import Gst
    folder = Path(tempfile.mkdtemp())
    names = []
    for number, (freq, buffers) in enumerate(((300, 50), (600, 100), (900, 150))):
        names.append(folder / f"{number}.ogg")
        pipeline = Gst.parse_launch(f"audiotestsrc num-buffers={buffers} freq={freq} samplesperbuffer=960 ! audio/x-raw,rate=48000 ! opusenc bitrate=32000 ! oggmux ! filesink location={names[-1]}")
        pipeline.set_state(Gst.State.PLAYING)
        assert pipeline.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR).type == Gst.MessageType.EOS
        pipeline.set_state(Gst.State.NULL)
    length = recording.join(names, folder / "ganz.ogg")
    sound = heard(folder / "ganz.ogg")
    assert abs(length - 6) < 0.1 and abs(len(sound) / 8000 - length) < 0.05, (length, len(sound) / 8000)
    for second, freq in ((0.5, 300), (1.4, 600), (2.6, 600), (3.4, 900), (5.6, 900)):
        assert abs(pitch(sound, second) - freq) <= 10, (second, pitch(sound, second))
    # Every packet as it was, and what was cut off in the middle gives what is whole.
    assert recording.packets((folder / "ganz.ogg").read_bytes())[2:] == [p for name in names for p in recording.packets(name.read_bytes())[2:]]
    cut = names[2].read_bytes()[:-300]
    (folder / "ab.ogg").write_bytes(cut)
    assert 1.5 < recording.join([folder / "ab.ogg"], folder / "x.ogg") < 3 and recording.join([], folder / "y.ogg") == 0
    # The same checksum as the program that wrote the piece.
    first = names[0].read_bytes()
    size = 28 + first[27]
    assert recording._crc(first[:22] + bytes(4) + first[26:size]) == int.from_bytes(first[22:26], "little")


def names():
    moment = datetime(2026, 12, 31, 13, 5)
    label = lambda name: audio.recording_label({"n": recording.file_name(name, moment)})[0]          # noqa: E731
    assert label("") == "Aufnahme" and label("Interview Erika") == "Interview Erika" and label("a/b\n c") == "a b c" and len(label("x" * 300)) == 80
    assert recording.clock(7.43) == "00:07,43" and recording.clock(3723.4) == "1:02:03,40"


def main():
    pieces()
    names()
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    folder = model.default_private_folder(first.user_id)
    text = lambda title: [{"t": "title", "x": title}, {"t": "body", "x": "Text"}]          # noqa: E731
    note = first.put("note", {"folder": folder, "created": 5, "modified": 5, "body": text("Besprechung")}, notify=False)["id"]
    other = first.put("note", {"folder": folder, "created": 4, "modified": 4, "body": text("Garten")}, notify=False)["id"]
    first.save()
    # Left behind by a crash.
    recording.folder().mkdir(parents=True)
    (recording.folder() / "rest.ogg").write_bytes(b"x")
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    window.open_note(note)
    cache = recording.folder()
    assert not cache.exists()
    editor = window.note_pane.editor

    window.record_audio()
    panel = window.recording
    assert panel.get_mapped() and panel.recorder.running and window.record_button.has_css_class("recording")
    # Go on writing while it records.
    editor.buffer.insert(editor.buffer.get_end_iter(), "\nMitgeschrieben")
    pause(2.2)
    assert len(panel.recorder.bars) > 10 and 0.3 < max(panel.recorder.bars) < 0.5, panel.recorder.bars[:5]
    assert not panel.play.get_sensitive() and "Aufnahme läuft …" in visible_texts(panel)
    shot(window, "aufnahme")
    # A second one: the first goes on.
    window.record_audio()
    assert window.recording is panel
    # Another note: it says where it belongs, and stays there.
    window.open_note(other)
    pause(0.3)
    assert "Kommt in „Besprechung“" in visible_texts(panel) and panel.recorder.running
    panel.record.emit("clicked")
    pause(0.2)
    first_part = panel.recorder.done
    assert not panel.recorder.running and panel.play.get_sensitive() and first_part > 2
    pause(0.8)
    assert panel.recorder.elapsed() == first_part, "in der Pause läuft nichts weiter"
    # Listen, back, on.
    panel.play.emit("clicked")
    pause(0.5)
    panel.skip(-15)
    assert panel.position() < 0.5
    panel.skip(15)
    until(lambda: not panel.playing, "Ende des Anhörens")
    assert abs(panel.place - first_part) < 0.1
    # And on with another tone.
    recording.SOURCE = TONE.format(900)
    panel.record.emit("clicked")
    pause(1.5)
    panel.record.emit("clicked")
    pause(0.2)
    shot(window, "aufnahme-pause")
    path, length = panel.recorder.whole()
    sound = heard(path)
    assert length > first_part + 1.2 and abs(len(sound) / 8000 - length) < 0.05, (length, first_part, len(sound) / 8000)
    assert abs(pitch(sound, 1) - 300) <= 10 and abs(pitch(sound, length - 0.6) - 900) <= 10
    panel.rename()
    pause(0.5)
    entry = next(w for w in widgets(window) if isinstance(w, Gtk.Entry) and w.get_mapped() and w.get_placeholder_text() == "Neue Aufnahme")
    entry.set_text("Interview")
    button = lambda label: next(w for w in widgets(window) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == label)          # noqa: E731
    button("Sichern").emit("clicked")
    pause(0.4)
    # The note is in the trash meanwhile: nothing is lost.
    engine.update(note, trashed=1.0)
    panel.finish.emit("clicked")
    pause(0.4)
    assert window.recording is panel and panel.finish.get_sensitive() and Path(path).exists()
    data = {key: value for key, value in engine.get(note)["data"].items() if key != "trashed"}
    engine.put("note", data, engine.get(note).get("share"), note)
    panel.finish.emit("clicked")
    until(lambda: window.recording is None, "gesichert")
    block = engine.get(note)["data"]["body"][-1]
    assert block["t"] == "file" and block["m"] == "audio/ogg" and audio.recording_label(block)[0] == "Interview" and abs(block["d"] - length) < 0.1, block
    assert any(b.get("x") == "Mitgeschrieben" for b in engine.get(note)["data"]["body"])
    assert len(heard(engine.fetch_file(block["f"], None))) == len(sound)
    assert not list(cache.iterdir()) and not window.record_button.has_css_class("recording")
    assert len(engine.get(other)["data"]["body"]) == 2

    # Narrow: below the note.
    window.open_note(note)
    window.set_default_size(1000, 760)
    pause(0.6)
    window.record_audio()
    pause(0.8)
    until(lambda: window.get_width() <= 1000 and window.note_area.get_orientation() == Gtk.Orientation.VERTICAL and window.recording.get_mapped(), "schmal")
    pause(0.5)
    shot(window, "aufnahme-schmal")
    # Closing the window asks; „Verwerfen“ leaves nothing behind.
    assert window.keep_recording()
    until(lambda: "Aufnahme verwerfen?" in visible_texts(window), "Rückfrage")
    assert window.recording is not None
    button("Abbrechen").emit("clicked")
    pause(0.4)
    assert window.recording.recorder.running
    window.recording.ask_close()
    pause(0.4)
    button("Verwerfen").emit("clicked")
    pause(0.4)
    assert window.recording is None and not list(cache.iterdir())
    # Without a microphone: said, and no panel.
    recording.SOURCE = "filesrc location=/gibt/es/nicht"
    window.record_audio()
    pause(0.4)
    assert window.recording is None or window.recording.recorder.error
    if window.recording is not None:
        window.recording.discard()
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")

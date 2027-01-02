"""Audio in notes (like Apple's audio recordings, without transcription): what a recording is called, its waveform, and
playing it inside the note. Recording itself is in recording.py."""

import re
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst
from .i18n import _

MIME = "audio/ogg"


def ensure_gst():
    if not Gst.is_initialized():
        Gst.init(None)


def duration_text(seconds):
    """0:07, 12:34, 1:02:03"""
    seconds = int(round(seconds or 0))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


BARS = 36          # bars of the waveform in the message bubble
WAVE_RATE = 4000   # samples per second read for the waveform


def peaks(samples, bars=BARS):
    """Loudness per bar of the waveform, 0.08…1 (square root, so quiet speech still shows), like the
    bars of a voice message in Apple's Messages. Same rules as AudioNotes.peaks on Android."""
    count = len(samples)
    if count == 0:
        return [0.08] * bars
    values = []
    for index in range(bars):
        start = index * count // bars
        end = max(start + 1, (index + 1) * count // bars)
        values.append(max(abs(sample) for sample in samples[start:end]))
    top = max(values) or 1
    return [round(max(0.08, (value / top) ** 0.5), 3) for value in values]


def measure(path, bars=BARS):
    """Read a recording (any format GStreamer knows) → (its waveform, its length in seconds) – blocking, run it in a
    thread. Only loudness and length leave this function, nothing is stored."""
    from array import array
    ensure_gst()
    pipeline = Gst.parse_launch(f"filesrc name=source ! decodebin ! audioconvert ! audioresample ! audio/x-raw,format=S16LE,channels=1,rate={WAVE_RATE} ! appsink name=sink sync=false")
    pipeline.get_by_name("source").set_property("location", str(path))
    sink = pipeline.get_by_name("sink")
    pipeline.set_state(Gst.State.PLAYING)
    data = bytearray()
    try:
        while True:
            sample = sink.emit("try-pull-sample", 5 * Gst.SECOND)
            if sample is None:
                break
            buffer = sample.get_buffer()
            ok, info = buffer.map(Gst.MapFlags.READ)
            if ok:
                data += info.data
                buffer.unmap(info)
    finally:
        pipeline.set_state(Gst.State.NULL)
    samples = array("h")
    samples.frombytes(bytes(data[:len(data) // 2 * 2]))
    return peaks(samples, bars), len(samples) / WAVE_RATE


def waveform(path, bars=BARS):
    return measure(path, bars)[0]


MONTHS = (_("Jan."), _("Feb."), _("März"), _("Apr."), _("Mai"), _("Juni"), _("Juli"), _("Aug."), _("Sept."), _("Okt."), _("Nov."), _("Dez."))


def recording_label(block, today=None):
    """Title and line below it on the player card, like Apple's: ("Aufnahme", "4. Okt. 2026 · 0:07").
    Same rules as AudioNotes.label on Android (test_audio.py / AudioLabelTest)."""
    name = block.get("n") or ""
    match = re.match(r"^(.*?)\s*(\d{4})-(\d{2})-(\d{2})[ _](\d{2})-(\d{2})\.\w+$", name)
    duration = duration_text(block.get("d")) if block.get("d") else ""
    if match and 1 <= int(match.group(3)) <= 12:
        title = match.group(1).strip() or _("Aufnahme")
        date = f"{int(match.group(4))}. {MONTHS[int(match.group(3)) - 1]} {match.group(2)}, {match.group(5)}:{match.group(6)}"
        return title, " · ".join(part for part in (date, duration) if part)
    title = name.rsplit(".", 1)[0] if "." in name else name
    return title or _("Audioaufnahme"), duration


def is_audio(block):
    return (block.get("m") or "").startswith("audio/")


class Player:
    """Plays one recording at a time inside a note; pause and seek (the message bubble in the note)."""

    def __init__(self):
        self.playbin = None
        self.on_state = None  # callback(state: "playing" | "paused" | "stopped")
        self.paused = False

    def play(self, path, on_state):
        ensure_gst()
        self.stop()
        self.on_state = on_state
        self.paused = False
        self.playbin = Gst.ElementFactory.make("playbin", None)
        self.playbin.set_property("uri", Path(path).resolve().as_uri())
        bus = self.playbin.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", lambda *_args: self.stop())
        bus.connect("message::error", lambda *_args: self.stop())
        self.playbin.set_state(Gst.State.PLAYING)
        on_state("playing")

    def toggle(self):
        """Pause or go on."""
        if self.playbin is None:
            return
        self.paused = not self.paused
        self.playbin.set_state(Gst.State.PAUSED if self.paused else Gst.State.PLAYING)
        if self.on_state is not None:
            self.on_state("paused" if self.paused else "playing")

    def position(self):
        if self.playbin is None:
            return 0.0
        ok, value = self.playbin.query_position(Gst.Format.TIME)
        return value / Gst.SECOND if ok else 0.0

    def duration(self):
        if self.playbin is None:
            return 0.0
        ok, value = self.playbin.query_duration(Gst.Format.TIME)
        return value / Gst.SECOND if ok and value > 0 else 0.0

    def seek(self, seconds):
        if self.playbin is None:
            return
        length = self.duration()
        seconds = max(0.0, min(seconds, length - 0.05) if length else seconds)
        self.playbin.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, int(seconds * Gst.SECOND))

    def stop(self):
        if self.playbin is not None:
            self.playbin.get_bus().remove_signal_watch()
            self.playbin.set_state(Gst.State.NULL)
            self.playbin = None
        self.paused = False
        if self.on_state is not None:
            callback, self.on_state = self.on_state, None
            callback("stopped")

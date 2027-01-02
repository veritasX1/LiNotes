"""Record beside the note (card 9225bb97), like Apple's Notes on the Mac: go on writing, pause, listen, 15 seconds back or on,
name it, then „Fertig“. Every pause finishes a piece of its own, so it can be heard at once; the pieces are put together
packet by packet, nothing is compressed twice. The microphone is open only while recording."""

import shutil
import struct
import tempfile
import time
import zlib
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gst, Gtk, Pango

from . import audio
from .dialogs import ask_text, confirm
from .filestore import private
from .i18n import _
from .icons import Icon, icon_button
from .sync import memory_dir

SOURCE = "autoaudiosrc"          # the tests put a tone here, never the microphone
STEP = 0.1                       # seconds per bar of the waveform
SKIP = 15
RATE = 48000                     # Opus always counts in 48 kHz


# --- pieces of Ogg/Opus → one ----------------------------------------------------------------------------------------

_MIRROR = bytes(int(f"{byte:08b}"[::-1], 2) for byte in range(256))


def _crc(data):
    """Ogg's checksum: the usual one with every bit the other way round."""
    value = zlib.crc32(data.translate(_MIRROR), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int.from_bytes(value.to_bytes(4, "little").translate(_MIRROR), "big")


def packets(data):
    """The packets of an Ogg file. A piece that was cut off gives what is whole."""
    found, open_, place = [], b"", 0
    while data[place:place + 4] == b"OggS" and place + 27 <= len(data):
        lacing = data[place + 27:place + 27 + data[place + 26]]
        place += 27 + len(lacing)
        for size in lacing:
            open_ += data[place:place + size]
            place += size
            if size < 255:
                if place <= len(data):
                    found.append(open_)
                open_ = b""
    return found


def samples(packet):
    """How long an Opus packet is (RFC 6716, 3.1)."""
    config, code = packet[0] >> 3, packet[0] & 3
    if config < 12:
        frame = (480, 960, 1920, 2880)[config & 3]
    elif config < 16:
        frame = (480, 960)[config & 1]
    else:
        frame = (120, 240, 480, 960)[config & 3]
    return frame * (1 if code == 0 else 2 if code < 3 else packet[1] & 63)


def _page(kind, granule, number, content):
    lacing, body = b"", b"".join(content)
    for packet in content:
        lacing += b"\xff" * (len(packet) // 255) + bytes([len(packet) % 255])
    head = struct.pack("<4sBBqIII", b"OggS", 0, kind, granule, 1, number, 0) + bytes([len(lacing)]) + lacing
    return head[:22] + struct.pack("<I", _crc(head + body)) + head[26:] + body


def join(pieces, target):
    """One file out of the pieces → its length in seconds."""
    head = tags = None
    sound = []
    for piece in pieces:
        found = packets(Path(piece).read_bytes())
        if len(found) > 2 and found[0].startswith(b"OpusHead"):
            head, tags = head or found[0], tags or found[1]
            sound += [packet for packet in found[2:] if packet]
    if head is None:
        return 0.0
    out = [_page(2, 0, 0, [head]), _page(0, 0, 1, [tags])]
    page, granule, room = [], 0, 0
    for index, packet in enumerate(sound):
        page.append(packet)
        granule += samples(packet)
        room += len(packet) // 255 + 1
        last = index == len(sound) - 1
        if last or room + len(sound[index + 1]) // 255 + 1 > 255 or len(page) == 50:
            out.append(_page(4 if last else 0, granule, len(out), page))
            page, room = [], 0
    Path(target).write_bytes(b"".join(out))
    return max(0.0, granule - struct.unpack_from("<H", head, 10)[0]) / RATE


def folder():
    """In memory, like every readable copy (filestore.py)."""
    return memory_dir() / "recordings"


def clean_up():
    """What a crash left behind lies there readable, and nobody would find it."""
    shutil.rmtree(folder(), ignore_errors=True)


# --- the microphone --------------------------------------------------------------------------------------------------

class Recorder:
    """Microphone → pieces in a private folder. [bars]: loudness, one per STEP."""

    def __init__(self, folder):
        audio.ensure_gst()
        private(Path(folder))
        self.folder = Path(tempfile.mkdtemp(dir=folder))
        self.pieces, self.bars = [], []
        self.pipeline = self.since = self.error = None
        self.done = 0.0          # seconds in finished pieces

    @property
    def running(self):
        return self.pipeline is not None

    def start(self):
        path = self.folder / f"{len(self.pieces)}.ogg"
        pipeline = Gst.parse_launch(f"{SOURCE} ! audioconvert ! audioresample ! level interval={int(STEP * Gst.SECOND)} post-messages=true "
                                    "! opusenc bitrate=32000 ! oggmux ! filesink name=sink")
        pipeline.get_by_name("sink").set_property("location", str(path))
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            pipeline.set_state(Gst.State.NULL)
            raise RuntimeError(_("LiNotes kann das Mikrofon gerade nicht benutzen."))
        self.pipeline, self.since, self.error = pipeline, time.monotonic(), None
        self.pieces.append(path)

    def listen(self):
        """What the pipeline has to say: loudness, or that the microphone is gone (error)."""
        bus = self.pipeline.get_bus() if self.pipeline else None
        while bus and (message := bus.pop_filtered(Gst.MessageType.ELEMENT | Gst.MessageType.ERROR)):
            if message.type == Gst.MessageType.ERROR:
                self.error = message.parse_error()[0].message
            elif (said := message.get_structure()) and said.get_name() == "level":
                self.bars.append(max(0.0, min(1.0, 10 ** (max(said.get_value("peak")) / 20))))

    def elapsed(self):
        return self.done + (time.monotonic() - self.since if self.running else 0)

    def size(self):
        return sum(piece.stat().st_size for piece in self.pieces if piece.exists())

    def pause(self):
        if not self.running:
            return
        self.listen()
        length = time.monotonic() - self.since
        if self.error is None:
            self.pipeline.send_event(Gst.Event.new_eos())          # lets oggmux write a complete file
            message = self.pipeline.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            if message is not None and message.type == Gst.MessageType.ERROR:
                self.error = message.parse_error()[0].message
        self.pipeline.set_state(Gst.State.NULL)
        self.pipeline = self.since = None
        self.done += length

    def whole(self):
        """Everything so far as one file → (path, seconds)."""
        target = self.folder / "ganz.ogg"
        self.done = join(self.pieces, target)
        return target, self.done

    def discard(self):
        if self.running:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
        shutil.rmtree(self.folder, ignore_errors=True)


# --- the panel -------------------------------------------------------------------------------------------------------

def clock(seconds):
    """00:07,43 – and 1:02:03,40"""
    hundredths = int(max(0, seconds) * 100)
    minutes, rest = divmod(hundredths, 6000)
    hours, minutes = divmod(minutes, 60)
    return (f"{hours}:" if hours else "") + f"{minutes:02d}:{rest // 100:02d},{rest % 100:02d}"


def file_name(title, moment):
    """The name before the date, as audio.recording_label reads it (here and on Android)."""
    title = " ".join("".join(c if c.isprintable() and c not in "/\\" else " " for c in title or "").split())[:80].strip()
    return f"{title or _('Aufnahme')} {moment:%Y-%m-%d %H-%M}.ogg"


class RecordPanel(Gtk.Box):
    """[deliver](path, name, seconds, answer): called by „Fertig“; answer(True) closes the panel, answer(False) keeps the
    recording. [gone]: the panel is closed."""

    def __init__(self, folder, note_id, title_of, limit, deliver, gone, toast):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["record-panel"], width_request=264)
        self.note_id, self.title_of, self.limit = note_id, title_of, limit
        self.deliver, self.gone, self.toast = deliver, gone, toast
        self.moment, self.name = datetime.now(), ""
        self.recorder, self.player = Recorder(folder), audio.Player()
        self.place = 0.0          # where listening goes on
        self.playing = self.busy = self.full = False

        actions = Gio.SimpleActionGroup()
        rename = Gio.SimpleAction.new("rename", None)
        rename.connect("activate", lambda *_a: self.rename())
        actions.add_action(rename)
        self.insert_action_group("recording", actions)
        menu = Gio.Menu()
        menu.append(_("Umbenennen …"), "recording.rename")

        head = Gtk.Box(spacing=6)
        close = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Aufnahme schließen"), css_classes=["circular", "flat"], valign=Gtk.Align.CENTER)
        close.connect("clicked", lambda _b: self.ask_close())
        head.append(close)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.title = Gtk.Label(label=_("Neue Aufnahme"), css_classes=["heading"], ellipsize=Pango.EllipsizeMode.END)
        names.append(self.title)
        names.append(Gtk.Label(label=_("Heute, {time}", time=f"{self.moment:%H:%M}"), css_classes=["caption", "dim-label"]))
        self.where = Gtk.Label(css_classes=["caption", "dim-label"], ellipsize=Pango.EllipsizeMode.END, visible=False)
        names.append(self.where)
        head.append(names)
        head.append(Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, tooltip_text=_("Mehr"), css_classes=["flat", "circular"], valign=Gtk.Align.CENTER))
        self.append(head)

        self.wave = Gtk.DrawingArea(content_height=96, vexpand=True, hexpand=True, css_classes=["record-wave"])
        self.wave.set_draw_func(self.draw)
        self.append(self.wave)
        self.time = Gtk.Label(label=clock(0), css_classes=["title-1", "numeric"])
        self.append(self.time)
        self.state = Gtk.Label(css_classes=["caption", "dim-label"])
        self.append(self.state)

        row = Gtk.Box(spacing=18, halign=Gtk.Align.CENTER)
        self.back = icon_button("back15", _("15 Sekunden zurück"), size=24)
        self.back.connect("clicked", lambda _b: self.skip(-SKIP))
        self.play = Gtk.Button(icon_name="media-playback-start-symbolic", css_classes=["flat", "circular"])
        self.play.connect("clicked", lambda _b: self.listen())
        self.on = icon_button("forward15", _("15 Sekunden vor"), size=24)
        self.on.connect("clicked", lambda _b: self.skip(SKIP))
        for button in (self.back, self.play, self.on):
            row.append(button)
        self.append(row)

        foot = Gtk.CenterBox(margin_bottom=4)
        self.record = Gtk.Button(css_classes=["circular", "record-button"], valign=Gtk.Align.CENTER)
        self.record.connect("clicked", lambda _b: self.pause() if self.recorder.running else self.go_on())
        foot.set_center_widget(self.record)
        self.finish = Gtk.Button(label=_("Fertig"), css_classes=["flat", "record-done"], valign=Gtk.Align.CENTER)
        self.finish.connect("clicked", lambda _b: self.complete())
        foot.set_end_widget(self.finish)
        self.append(foot)

        self.timer = None
        try:
            self.recorder.start()
        except Exception:
            self.recorder.discard()
            raise
        self.timer = GLib.timeout_add(50, self.tick)
        self.show_state()

    # What it looks like

    def draw(self, area, cr, width, height):
        """The marker stands still in the middle, the bars run past it."""
        color, middle, step = area.get_color(), width / 2, 4
        now = self.position() / STEP
        cr.set_line_width(2.2)
        cr.set_line_cap(1)
        for index in range(max(0, int(now - middle / step)), min(len(self.recorder.bars), int(now + middle / step) + 1)):
            x = middle + (index - now) * step
            size = max(1.0, self.recorder.bars[index] ** 0.5 * min(height / 2 - 8, 80))
            cr.set_source_rgba(color.red, color.green, color.blue, 0.85 if index < now else 0.35)
            cr.move_to(x, height / 2 - size)
            cr.line_to(x, height / 2 + size)
            cr.stroke()
        cr.set_source_rgb(0.902, 0.635, 0)          # --accent-bg-color in style.css
        cr.rectangle(middle - 1, 2, 2, height - 4)
        cr.fill()

    def position(self):
        if self.recorder.running:
            return self.recorder.elapsed()
        return self.player.position() if self.playing else self.place

    def show_state(self):
        running = self.recorder.running
        self.record.set_child(Gtk.Image(icon_name="media-playback-pause-symbolic" if running else "media-record-symbolic", pixel_size=22))
        label = _("Aufnahme anhalten") if running else _("Aufnahme fortsetzen")
        self.record.set_tooltip_text(label)
        self.record.update_property([Gtk.AccessibleProperty.LABEL], [label])
        going = self.playing and not self.player.paused
        self.play.set_icon_name("media-playback-pause-symbolic" if going else "media-playback-start-symbolic")
        label = _("Anhalten") if going else _("Anhören")
        self.play.set_tooltip_text(label)
        self.play.update_property([Gtk.AccessibleProperty.LABEL], [label])
        for button in (self.back, self.play, self.on):
            button.set_sensitive(not running and not self.busy and self.recorder.done > 0)
        self.record.set_sensitive(not self.busy and not self.full)
        self.finish.set_sensitive(not self.busy)
        self.state.set_label(_("Aufnahme läuft …") if running else _("Wird gesichert …") if self.busy else _("Pause"))
        self.time.set_label(clock(self.position()))
        self.wave.queue_draw()

    def follow(self, shown):
        """Another note is open meanwhile: say where the recording will be."""
        away = shown != self.note_id
        self.where.set_visible(away)
        if away:
            self.where.set_label(_("Kommt in „{title}“", title=self.title_of(self.note_id)))

    def tick(self):
        if self.recorder.running:
            self.recorder.listen()
            if self.recorder.error:
                self.pause()
                self.toast(_("Aufnahme angehalten: {error}", error=self.recorder.error))
            elif self.recorder.size() > self.limit * 0.97:
                self.full = True
                self.pause()
                self.toast(_("Länger geht nicht: Eine Aufnahme hat höchstens {value} MB, etwa 90 Minuten.", value=self.limit // 1024 // 1024))
        if self.recorder.running or self.playing:
            self.time.set_label(clock(self.position()))
            self.wave.queue_draw()
        return True

    # What one can do

    def pause(self):
        self.recorder.pause()
        self.place = self.recorder.whole()[1]
        self.show_state()

    def go_on(self):
        self.stop_listening()
        try:
            self.recorder.start()
        except Exception as error:
            self.toast(_("Aufnahme nicht möglich: {error}", error=error))
        self.show_state()

    def stop_listening(self):
        if self.playing:
            self.place = self.player.position()
            self.player.stop()

    def listen(self):
        if self.recorder.running or self.busy:
            return
        if self.playing:
            self.player.toggle()
            return
        begin = self.place if self.place < self.recorder.done - 0.2 else 0.0
        self.playing = True
        self.player.play(self.recorder.folder / "ganz.ogg", self.heard)
        if begin:
            self.player.playbin.get_state(2 * Gst.SECOND)          # it must be there before it can jump
            self.player.seek(begin)

    def heard(self, state):
        if state == "stopped":
            self.playing = False
            self.place = self.recorder.done
        self.show_state()

    def skip(self, seconds):
        place = max(0.0, min(self.position() + seconds, self.recorder.done))
        if self.playing:
            self.player.seek(place)
        self.place = place
        self.show_state()

    def rename(self):
        def named(text, _choice):
            self.name = text
            self.title.set_label(text)
        ask_text(self.get_root(), _("Aufnahme umbenennen"), named, text=self.name, placeholder=_("Neue Aufnahme"))

    def complete(self):
        if self.recorder.running:
            self.pause()
        self.stop_listening()
        path, length = self.recorder.whole()
        if length < 0.5:
            self.toast(_("Die Aufnahme war zu kurz."))
            self.show_state()
            return
        self.busy = True
        self.show_state()
        self.deliver(path, file_name(self.name, self.moment), length, self.answered)

    def answered(self, kept):
        self.busy = False
        if kept:
            self.discard()
        else:
            self.show_state()

    def ask_close(self, then=None):
        """Throws the recording away, after a question."""
        def yes():
            self.discard()
            if then:
                then()
        if self.busy:
            return
        confirm(self.get_root(), _("Aufnahme verwerfen?"), _("Sie ist noch nicht in der Notiz und lässt sich danach nicht wiederherstellen."), _("Verwerfen"), yes)

    def discard(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        self.player.stop()
        self.recorder.discard()
        self.gone()

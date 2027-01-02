"""Rich text editor for notes, modelled on Apple's Notes.

The buffer holds plain text. Paragraph styles are tags covering whole lines
(including the line break), inline styles are tags on character ranges.
List markers (bullets, numbers, check circles) are drawn in the left margin,
so the text itself stays clean. Images are child anchors.
"""

import math
import re
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Pango", "1.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Graphene, Gtk, Pango

from . import audio, calc, hints, linkpreview, mathtex, model, syntax, textsize
from .links import open_link
from .table import NoteTable
from .i18n import _, one_decimal


PARAGRAPHS = ("title", "heading", "subheading", "body", "mono", "quote",
              "bullet", "dash", "number", "check", "code") + hints.KINDS
# Code colors (Profi-Funktion; only displayed, never stored as spans).
SYNTAX_COLORS = {"keyword": (0.61, 0.32, 0.88), "string": (0.10, 0.58, 0.32), "comment": (0.52, 0.52, 0.55),
                 "number": (0.88, 0.48, 0.0)}
LISTS = ("bullet", "dash", "number", "check")
# Headings that can be collapsed (like Apple): rank – a section ends at the next heading of the same or a higher rank.
FOLDABLE = {"heading": 1, "subheading": 2}
RANKS = {"title": 0, "heading": 1, "subheading": 2}
# Highlight colors like in Apple's Notes; "h" (yellow) is the original one and stays as it is.
HIGHLIGHTS = {
    "h": (1.0, 0.85, 0.24), "h:orange": (1.0, 0.62, 0.04), "h:pink": (1.0, 0.44, 0.66),
    "h:purple": (0.75, 0.48, 0.94), "h:mint": (0.30, 0.85, 0.75), "h:blue": (0.35, 0.78, 0.98),
}
# Text colors like in Apple's Notes, and a choice of fonts (same on every device).
TEXT_COLORS = {
    "c:purple": (0.61, 0.32, 0.88), "c:pink": (0.88, 0.27, 0.50), "c:orange": (0.88, 0.48, 0.0),
    "c:mint": (0.07, 0.65, 0.58), "c:blue": (0.11, 0.55, 0.88),
}
FONTS = {"f:serif": "Serif", "f:mono": "Monospace"}
# Groups where only one value per character makes sense.
EXCLUSIVE = (tuple(HIGHLIGHTS), tuple(TEXT_COLORS), tuple(FONTS))
INLINE = ("b", "i", "u", "s") + tuple(HIGHLIGHTS) + tuple(TEXT_COLORS) + tuple(FONTS)
ALIGNMENTS = {"center": Gtk.Justification.CENTER, "right": Gtk.Justification.RIGHT}
# Web addresses that become clickable links (trailing punctuation is not part of the address).
# Web addresses, mail and phone links, and the way back into LiMail/LiCal (Zusammenspiel; card 0cb30240).
LINK = re.compile(r"(?:https?://|www\.|(?:mailto|tel):|(?:limail|lical|linotes)://)[^\s<>\"']+[^\s<>\"'.,;:!?)\]]")
MAX_INDENT = 4
INDENT = 26
LIST_MARGIN = 30
# Note boxes (b51e91a0): room beside the text for the sign and the chevron, and above and below the box.
BOX_MARGIN = 48
BOX_GAP = 4
BOX_PAD = 8
OBJECT = "￼"

ACCENT = (0.90, 0.64, 0.0)
# 079d2369: text in the accent color needs 4.5:1. Light: #8A5D00 (5.8:1 on white; #B87D00 had 3.5:1,
# #E6A300 2.2:1). Dark keeps the bright tones from before: links/footnotes #B87D00, results/mentions ACCENT.
ACCENT_TEXT_LIGHT = (0.54, 0.365, 0.0)
ACCENT_TEXT_DARK = (0.72, 0.49, 0.0)


class FootnoteList(Gtk.Box):
    """Under the note: "Fußnoten und Quellen" with the numbered texts (follows the editor)."""

    def __init__(self, editor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=36, margin_end=36,
                         margin_bottom=24, visible=False)
        self.add_css_class("footnote-list")
        editor.connect("footnotes-changed", lambda _editor, texts: self.show(texts))

    def show(self, texts):
        while (child := self.get_first_child()) is not None:
            self.remove(child)
        if texts:
            self.append(Gtk.Separator(margin_bottom=6))
            self.append(Gtk.Label(label=_("Fußnoten und Quellen"), xalign=0, css_classes=["heading"]))
            for number, text in enumerate(texts, 1):
                row = Gtk.Box(spacing=8)
                row.append(Gtk.Label(label=f"{number}", xalign=1, width_chars=2, valign=Gtk.Align.START,
                                     css_classes=["footnote-number"]))
                row.append(Gtk.Label(label=text, xalign=0, wrap=True, hexpand=True, selectable=True))
                self.append(row)
        self.set_visible(bool(texts))


class LinkedFrom(Gtk.Box):
    """Under the note: "Verlinkt von" with the notes that link here (a4cbb82d). A click opens one, like a link in the text."""

    def __init__(self, sync, editor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=36, margin_end=36, margin_bottom=24, visible=False)
        self.add_css_class("linked-from")
        self.sync, self.editor, self.note_id, self.shown = sync, editor, None, None

    def show_for(self, note_id):
        self.note_id = note_id
        self.refresh()

    def refresh(self):
        notes = model.linked_from(self.sync.objects("note"), self.note_id) if self.note_id else []
        wanted = [(note["id"], model.note_title(note), model.short_date(model.modified(note))) for note in notes]
        if wanted == self.shown:
            return
        self.shown = wanted
        while (child := self.get_first_child()) is not None:
            self.remove(child)
        if wanted:
            self.append(Gtk.Separator(margin_bottom=6))
            self.append(Gtk.Label(label=_("Verlinkt von"), xalign=0, css_classes=["heading"]))
        for note_id, title, when in wanted:
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            line.append(Gtk.Label(label=when, css_classes=["dim-label"]))
            button = Gtk.Button(child=line, css_classes=["flat"])
            button.connect("clicked", lambda _b, target=note_id: self.editor.emit("open-note", target, ""))
            self.append(button)
        self.set_visible(bool(wanted))


# Waveforms of recordings by file id (file ids never change content).
WAVEFORMS = {}
LENGTHS = {}          # of sounds whose block has none: attached, not recorded here (card 4be97e39). Only shown, the note stays as it is.


class NoteEditor(Gtk.TextView):
    """Emits "changed" (debounced) when the content was edited."""

    __gsignals__ = {
        "edited": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "style-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # ">>" was typed: the window offers notes to link to.
        "link-requested": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "open-note": (GObject.SignalFlags.RUN_FIRST, None, (str, str)),          # id, heading or ""
        # A click on an attached file (argument: the file block).
        "open-file": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        # A web address was finished alone on a line (Enter or pasted): the window may make a preview.
        "link-line": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        # The footnotes changed (texts in reading order) – the note pane lists them under the note.
        "footnotes-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, image_loader=None):
        super().__init__()
        self.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.set_justified(textsize.load_justify())
        self.set_left_margin(36)
        self.set_right_margin(36)
        self.set_top_margin(8)
        self.set_bottom_margin(80)
        self.set_pixels_below_lines(3)
        self.add_css_class("note-editor")
        self.image_loader = image_loader
        self.anchors = {}
        self.player = audio.Player()  # recordings play inside the note
        self.loading = False
        self.auto_sort_checked = False
        self.typing_inline = None
        # Title of a note by id (None if it is gone) – note links show the current title.
        self.note_title = lambda _note_id: None
        self.link_start = None
        self.link_kind = "note"  # or "mention" after "@"
        # People who can be @-mentioned here [(user id, name)] – only in shared notes, like Apple.
        self.mention_people = lambda: []
        self.user_name = lambda _user_id: None
        # While the note choice after ">>" is open, it gets ↑/↓/Enter/Esc first.
        self.link_keys = None

        buffer = self.get_buffer()
        self.buffer = buffer
        self.make_tags()
        # 079d2369: accent text follows light/dark (tags are made once, so recolor them on a switch)
        try:
            styles = Adw.StyleManager.get_default()
            watch = styles.connect("notify::dark", lambda *_: self.recolor_accent_text())
            self.connect("destroy", lambda *_: styles.disconnect(watch))
        except Exception:
            pass
        buffer.connect("insert-text", self.on_insert_before)
        buffer.connect_after("insert-text", self.on_insert_after)
        buffer.connect("changed", self.on_changed)
        buffer.connect("mark-set", self.on_mark_set)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

        click = Gtk.GestureClick()
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.on_click)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self.on_motion)
        self.add_controller(motion)

        self.pending_line_style = None
        self.pending_alignment = None
        self.edit_source = None
        self.room = 0

    # ========================================================
    # WIDTH
    # ========================================================

    def do_measure(self, orientation, for_size):
        """Tables, pictures and cards in the note never decide how wide the editor is: a wide one pushed the running
        text out of the window as well (card 36566e39). They get the room there is – see fit_objects."""
        least, natural, first, second = Gtk.TextView.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            least = min(least, 200)
            natural = max(least, natural)
            first = second = -1   # only heights have a baseline
        return least, natural, first, second

    def do_size_allocate(self, width, height, baseline):
        Gtk.TextView.do_size_allocate(self, width, height, baseline)
        room = max(100, width - self.get_left_margin() - self.get_right_margin())
        if room != self.room:
            self.room = room
            # Not from inside the allocation: it asks for a new one.
            GLib.idle_add(self.fit_objects, priority=GLib.PRIORITY_HIGH_IDLE)

    def fit_objects(self):
        for entry in list(self.anchors.values()):
            self.fit_object(entry)
        return False

    def fit_object(self, entry):
        """Table, picture or card: as wide as it likes, at most the room beside the margins."""
        if not self.room:
            return
        widget = entry["picture"]
        if entry.get("table"):
            entry["table"].fit(self.room)
        elif getattr(widget, "wish", None):
            width, height = widget.wish
            fitting = min(width, self.room)
            widget.set_size_request(fitting, height * fitting // width if height > 0 else height)

    def wish_size(self, widget, width, height=-1):
        widget.wish = (width, height)
        fitting = min(width, self.room or width)
        widget.set_size_request(fitting, height * fitting // width if height > 0 else height)

    # ========================================================
    # TAGS
    # ========================================================

    def make_tags(self):
        table = self.buffer.get_tag_table()

        def tag(name, **properties):
            new = Gtk.TextTag(name=name)
            for key, value in properties.items():
                new.set_property(key.replace("_", "-"), value)
            table.add(new)
            return new

        # Titles and headings stay ragged with justified text (Blocksatz is for running text).
        tag("title", scale=1.9, weight=Pango.Weight.BOLD, pixels_below_lines=8, justification=Gtk.Justification.LEFT)
        tag("heading", scale=1.45, weight=Pango.Weight.BOLD, pixels_above_lines=6, pixels_below_lines=4,
            justification=Gtk.Justification.LEFT)
        tag("subheading", scale=1.18, weight=Pango.Weight.SEMIBOLD, pixels_above_lines=4, justification=Gtk.Justification.LEFT)
        tag("body")
        tag("mono", family="Monospace", scale=0.92)
        tag("code", family="Monospace", scale=0.92, paragraph_background_rgba=rgba(0.5, 0.5, 0.55, 0.12),
            left_margin=48, right_margin=48, justification=Gtk.Justification.LEFT)
        for lang in syntax.LANGUAGES:
            tag("lang-" + lang)
        for kind, color in SYNTAX_COLORS.items():
            tag("syn-" + kind, foreground_rgba=rgba(*color))
        self.get_buffer().get_tag_table().lookup("syn-comment").set_property("style", Pango.Style.ITALIC)
        tag("quote", left_margin=20, foreground_rgba=quiet_text(), style=Pango.Style.ITALIC)
        for name in hints.KINDS:
            tag(name)
        tag("box-first", pixels_above_lines=BOX_GAP + BOX_PAD)
        tag("box-last", pixels_below_lines=BOX_GAP + BOX_PAD)
        for name in LISTS:
            tag(name)
        for level in range(1, MAX_INDENT + 1):
            tag(f"l{level}")
        tag("checked", foreground_rgba=quiet_text())

        tag("b", weight=Pango.Weight.BOLD)
        tag("i", style=Pango.Style.ITALIC)
        tag("u", underline=Pango.Underline.SINGLE)
        tag("s", strikethrough=True)
        for name, color in HIGHLIGHTS.items():
            tag(name, background_rgba=rgba(*color, 0.45))
        for name, color in TEXT_COLORS.items():
            tag(name, foreground_rgba=rgba(*color))
        for name, family in FONTS.items():
            tag(name, family=family)
        # Paragraph alignment ("a" on the block); left is the default.
        for name, justification in ALIGNMENTS.items():
            tag("a-" + name, justification=justification)
        # Web addresses: shown as links, a click opens them (not saved – found again on every change).
        tag("link", foreground_rgba=accent_text(), underline=Pango.Underline.SINGLE)
        tag("image", pixels_above_lines=6, pixels_below_lines=6)
        # Collapsed sections: the heading line carries "collapsed", its content is hidden by "folded".
        # A result filled in after "=" (accent color until the note is opened again).
        tag("calc", foreground_rgba=accent_text(strong=True), weight=Pango.Weight.SEMIBOLD)
        # Lines someone else changed since my last view (like Apple's highlights; not saved).
        tag("changed", paragraph_background_rgba=rgba(*ACCENT, 0.16))
        tag("collapsed")
        tag("folded", invisible=True)
        self.update_margins()

    def update_margins(self):
        """List and indentation margins depend on the level."""
        table = self.buffer.get_tag_table()
        for name in LISTS:
            table.lookup(name).set_property("left-margin", self.get_left_margin() + LIST_MARGIN)
        for name in hints.KINDS:
            table.lookup(name).set_property("left-margin", self.get_left_margin() + BOX_MARGIN)
            table.lookup(name).set_property("right-margin", self.get_right_margin() + 12)
        for level in range(1, MAX_INDENT + 1):
            table.lookup(f"l{level}").set_property(
                "left-margin", self.get_left_margin() + LIST_MARGIN + INDENT * level,
            )
        # Indent tags must win over list tags.
        for level in range(1, MAX_INDENT + 1):
            table.lookup(f"l{level}").set_priority(table.get_size() - 1)

    # ========================================================
    # LINES
    # ========================================================

    def line_bounds(self, line):
        start = self.buffer.get_iter_at_line(line)[1]
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        # Include the line break so the paragraph style survives edits.
        with_break = end.copy()
        with_break.forward_char()
        return start, end, with_break

    def line_style(self, line):
        start, _end, with_break = self.line_bounds(line)
        probe = start if not start.equal(with_break) else start
        for name in PARAGRAPHS:
            tag = self.buffer.get_tag_table().lookup(name)
            if probe.has_tag(tag):
                return name
        if line == self.buffer.get_line_count() - 1 and self.pending_line_style:
            return self.pending_line_style
        return "body"

    def line_level(self, line):
        start, _end, _with_break = self.line_bounds(line)
        for level in range(MAX_INDENT, 0, -1):
            if start.has_tag(self.buffer.get_tag_table().lookup(f"l{level}")):
                return level
        return 0

    def line_checked(self, line):
        start, _end, _with_break = self.line_bounds(line)
        return start.has_tag(self.buffer.get_tag_table().lookup("checked"))

    def set_line_style(self, line, style, level=None, checked=None):
        start, _end, with_break = self.line_bounds(line)
        buffer = self.buffer
        if level is None:
            level = self.line_level(line)
        if checked is None:
            checked = self.line_checked(line)
        for name in PARAGRAPHS + ("checked",) + tuple(f"l{n}" for n in range(1, MAX_INDENT + 1)):
            buffer.remove_tag_by_name(name, start, with_break)
        buffer.apply_tag_by_name(style, start, with_break)
        if style in LISTS and level:
            buffer.apply_tag_by_name(f"l{level}", start, with_break)
        if style == "check" and checked:
            buffer.apply_tag_by_name("checked", start, with_break)
        if start.equal(with_break):
            # Empty last line: remember the style for the next typed text.
            self.pending_line_style = style
        self.queue_draw()

    def current_line(self):
        return self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_line()

    def selected_lines(self):
        bounds = self.buffer.get_selection_bounds()
        if bounds:
            return range(bounds[0].get_line(), bounds[1].get_line() + 1)
        return range(self.current_line(), self.current_line() + 1)

    # ========================================================
    # EDITING
    # ========================================================

    def on_insert_before(self, buffer, location, text, length):
        if self.loading:
            return
        line = location.get_line()
        self.insert_context = (line, self.line_style(line), self.line_level(line))
        # Inline styles continue from the character before the cursor.
        before = location.copy()
        if self.typing_inline is not None:
            self.insert_inline = set(self.typing_inline)
        elif before.backward_char() and not before.ends_line():
            self.insert_inline = {name for name in INLINE if before.has_tag(buffer.get_tag_table().lookup(name))}
        else:
            self.insert_inline = set()

    def on_insert_after(self, buffer, location, text, length):
        if self.loading:
            return
        line, style, level = self.insert_context
        end_line = location.get_line()
        start = location.copy()
        start.backward_chars(len(text))
        for name in INLINE:
            buffer.remove_tag_by_name(name, start, location)
        for name in self.insert_inline:
            buffer.apply_tag_by_name(name, start, location)
        self.trim_note_links(start, location)
        for number in range(line, end_line + 1):
            if number == line:
                self.set_line_style(number, style, level)
            else:
                self.set_line_style(number, style if style not in ("title",) else "body", level, checked=False)
        self.pending_line_style = None
        if self.pending_alignment and self.pending_alignment[0] == line:
            self.set_alignment(self.pending_alignment[1], range(line, end_line + 1))
        self.pending_alignment = None
        if not self.loading:
            self.check_link_lines(line, end_line, text)
        if text == "=" and location.ends_line():
            # Like Apple's Math Notes: "12,5 * 4 =" gets its result.
            mark = buffer.create_mark(None, location, False)
            GLib.idle_add(lambda: self.insert_calculation(mark) and False)
        if text == ">" and not self.link_start:
            # ">>" links to another note, like in Apple's Notes.
            before = location.copy()
            if before.backward_chars(2) and buffer.get_text(before, location, False) == ">>":
                self.link_start = buffer.create_mark(None, before, True)
                self.link_kind = "note"
                GLib.idle_add(lambda: self.emit("link-requested") and False)
        if text == "@" and not self.link_start:
            # "@" mentions someone the note is shared with (not in e-mail addresses).
            at = location.copy()
            at.backward_char()
            previous = at.copy()
            word_start = at.starts_line() or (previous.backward_char() and previous.get_char() in (" ", "\t", "(", OBJECT))
            if word_start and self.mention_people():
                self.link_start = buffer.create_mark(None, at, True)
                self.link_kind = "mention"
                GLib.idle_add(lambda: self.emit("link-requested") and False)

    def on_changed(self, buffer):
        self.queue_draw()
        if self.loading:
            return
        self.highlight_code()
        GLib.idle_add(lambda: self.renumber_footnotes() and False)
        self.mark_links()
        self.refold(editing=True)
        if self.edit_source is not None:
            GLib.source_remove(self.edit_source)
        self.edit_source = GLib.timeout_add(700, self.emit_edited)

    def emit_edited(self):
        self.edit_source = None
        self.emit("edited")
        return False

    def flush(self):
        """Emit a pending edit right away (before switching notes)."""
        if self.edit_source is not None:
            GLib.source_remove(self.edit_source)
            self.edit_source = None
            self.emit("edited")

    def on_mark_set(self, buffer, location, mark):
        if mark.get_name() == "insert":
            self.typing_inline = None
            self.emit("style-changed")

    def on_key(self, controller, keyval, keycode, state):
        control = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        key = Gdk.keyval_to_lower(keyval)

        if self.link_keys and self.link_keys(keyval):
            return True

        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not control:
            return self.handle_return()

        if keyval == Gdk.KEY_BackSpace and not control:
            return self.handle_backspace()

        if keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            line = self.current_line()
            if self.line_style(line) in LISTS or self.buffer.get_selection_bounds():
                self.indent(-1 if (shift or keyval == Gdk.KEY_ISO_Left_Tab) else 1)
                return True
            return False

        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        if control and alt:
            # Like Apple (Control-Command-Up/Down): move the line or list item.
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.move_line(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if key == Gdk.KEY_h:
                self.set_highlight("h")
                return True
        if control and shift and key == Gdk.KEY_d:
            self.insert_divider()
            return True
        if control and not shift and not alt and key == Gdk.KEY_k:
            self.start_link()
            return True

        if control and shift:
            shortcuts = {
                Gdk.KEY_t: "title", Gdk.KEY_h: "heading", Gdk.KEY_j: "subheading",
                Gdk.KEY_b: "body", Gdk.KEY_l: "check", Gdk.KEY_m: "mono",
                Gdk.KEY_7: "bullet", Gdk.KEY_ampersand: "bullet",
                Gdk.KEY_8: "dash", Gdk.KEY_parenleft: "dash",
                Gdk.KEY_9: "number", Gdk.KEY_parenright: "number",
            }
            if key in shortcuts:
                self.apply_paragraph(shortcuts[key])
                return True
            if key == Gdk.KEY_u:
                self.toggle_checked_current()
                return True
        elif control:
            inline = {Gdk.KEY_b: "b", Gdk.KEY_i: "i", Gdk.KEY_u: "u"}
            if key in inline:
                self.toggle_inline(inline[key])
                return True
            if keyval in (Gdk.KEY_apostrophe, Gdk.KEY_numbersign):
                self.apply_paragraph("quote")
                return True
            if keyval == Gdk.KEY_bracketright:
                self.indent(1)
                return True
            if keyval == Gdk.KEY_bracketleft:
                self.indent(-1)
                return True
        return False

    def handle_return(self):
        buffer = self.buffer
        if buffer.get_selection_bounds():
            buffer.delete_selection(True, True)
        line = self.current_line()
        style = self.line_style(line)
        level = self.line_level(line)
        start, end, _with_break = self.line_bounds(line)
        text = buffer.get_text(start, end, False).replace(OBJECT, "")

        if self.is_collapsed(line):
            # Like Apple: typing on into a collapsed section opens it.
            self.toggle_fold(line)
            start, end, _with_break = self.line_bounds(line)

        if style == "body" and text.strip() in ("---", "—-", "–-", "—", "___"):
            # "---" and Enter becomes a divider (Android keyboards turn "--" into a dash).
            buffer.begin_user_action()
            buffer.delete(start, end)
            self.insert_divider()
            buffer.end_user_action()
            self.emit_style()
            return True

        if style in ("code",) + hints.KINDS and not text.strip():
            # An empty code line ends the code block (like an empty list item ends a list), an empty line in a note box the box.
            self.set_line_style(line, "body", 0, checked=False)
            self.emit_style()
            return True

        if style in LISTS and not text.strip():
            # An empty list item ends the list (or outdents first).
            if level:
                self.set_line_style(line, style, level - 1)
            else:
                self.set_line_style(line, "body", 0, checked=False)
            self.emit_style()
            return True

        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line_start = buffer.create_mark(None, buffer.get_iter_at_line(line)[1], True)
        buffer.begin_user_action()
        self.loading = True
        buffer.insert(cursor, "\n")
        self.loading = False
        new_line = line + 1
        # The old line keeps its style; the new one continues lists, but
        # titles and headings are followed by normal text.
        self.set_line_style(line, style, level)
        next_style = style if style in LISTS + ("mono", "quote", "body", "code") + hints.KINDS else "body"
        # Inline styles of the split text stay where they were; new text is plain.
        self.set_line_style(new_line, next_style, level if next_style in LISTS else 0, checked=False)
        if style == "code":
            self.set_code_language(self.line_language(line), [new_line])
        # Like Notes: the alignment carries on to the next line.
        first = buffer.get_iter_at_mark(line_start)
        buffer.delete_mark(line_start)
        for name in ALIGNMENTS:
            if first.has_tag(buffer.get_tag_table().lookup("a-" + name)):
                self.set_alignment(name, [line, new_line])
                # An empty last line has nothing to carry the tag yet.
                self.pending_alignment = (new_line, name)
        buffer.end_user_action()
        self.scroll_mark_onscreen(buffer.get_insert())
        self.emit_style()
        return True

    def handle_backspace(self):
        buffer = self.buffer
        if buffer.get_selection_bounds():
            return False
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        if not cursor.starts_line():
            return False
        line = cursor.get_line()
        style = self.line_style(line)
        if style in LISTS + ("quote",) + hints.KINDS:
            # Backspace at the start of a list item removes the marker first.
            level = self.line_level(line)
            if level:
                self.set_line_style(line, style, level - 1)
            else:
                self.set_line_style(line, "body", 0, checked=False)
            self.emit_style()
            self.on_changed(buffer)
            return True
        if line > 0 and buffer.get_iter_at_line(line - 1)[1].get_child_anchor() in self.anchors:
            # Right after a divider, backspace removes it; after a photo it does nothing –
            # text joined into an object line would get lost.
            if self.is_divider(line - 1):
                buffer.delete(buffer.get_iter_at_line(line - 1)[1], buffer.get_iter_at_line(line)[1])
                self.on_changed(buffer)
            return True
        return False

    def emit_style(self):
        self.emit("style-changed")
        self.on_changed(self.buffer)

    # ========================================================
    # FORMATTING (used by the toolbar and menus)
    # ========================================================

    def apply_paragraph(self, style):
        lines = list(self.selected_lines())
        # Toggling a list style or a note box off returns to body text, like in Notes.
        if style in LISTS + hints.KINDS and all(self.line_style(line) == style for line in lines):
            style = "body"
        if style in hints.KINDS + ("body",):
            # A collapsed box is one thing: what is hidden in it changes along.
            lines = sorted({other for line in lines for other in
                            (range(line, self.section_end(line) + 1) if self.hint_kind(line) and self.is_collapsed(line) else (line,))})
        for line in lines:
            if style not in hints.KINDS and self.hint_kind(line):
                start, _end, with_break = self.line_bounds(line)
                self.buffer.remove_tag_by_name("collapsed", start, with_break)
            level = self.line_level(line) if style in LISTS else 0
            self.set_line_style(line, style, level, checked=False if style != "check" else None)
        self.emit_style()

    def set_highlight(self, name, group=None):
        """Mark the selection (or the next typed text) in one color; name None removes
        the marking. One color per character – a new one replaces the old. The same
        works for text colors and fonts (group: the names that exclude each other)."""
        group = group or next((g for g in EXCLUSIVE if name in g), tuple(HIGHLIGHTS))
        buffer = self.buffer
        bounds = buffer.get_selection_bounds()
        if not bounds:
            current = set(self.active_inline())
            same = name in current
            current -= set(group)
            if name and not same:
                current.add(name)
            self.typing_inline = current
            self.emit("style-changed")
            return
        start, end = bounds
        everything = name is not None
        if name:
            tag = buffer.get_tag_table().lookup(name)
            probe = start.copy()
            while probe.compare(end) < 0:
                if not probe.has_tag(tag) and probe.get_char() not in ("\n", OBJECT):
                    everything = False
                    break
                probe.forward_char()
        for other in group:
            buffer.remove_tag_by_name(other, start, end)
        if name and not everything:
            buffer.apply_tag_by_name(name, start, end)
        self.emit_style()

    def set_text_color(self, name):
        self.set_highlight(name, tuple(TEXT_COLORS))

    def set_font(self, name):
        self.set_highlight(name, tuple(FONTS))

    def line_alignment(self, line):
        start = self.buffer.get_iter_at_line(line)[1]
        for name in ALIGNMENTS:
            if start.has_tag(self.buffer.get_tag_table().lookup("a-" + name)):
                return name
        return None

    def set_justified(self, on):
        """Blocksatz (per device, like the text size): running text fills the line."""
        self.set_justification(Gtk.Justification.FILL if on else Gtk.Justification.LEFT)

    # --- code (Profi-Funktion) ---

    def line_language(self, line):
        start = self.line_bounds(line)[0]
        table = self.buffer.get_tag_table()
        return next((lang for lang in syntax.LANGUAGES if start.has_tag(table.lookup("lang-" + lang))), None)

    def set_code_language(self, lang, lines=None):
        for line in (lines if lines is not None else self.selected_lines()):
            start, _end, with_break = self.line_bounds(line)
            for other in syntax.LANGUAGES:
                self.buffer.remove_tag_by_name("lang-" + other, start, with_break)
            if lang in syntax.LANGUAGES:
                self.buffer.apply_tag_by_name("lang-" + lang, start, with_break)
        self.highlight_code()

    def make_code(self, lang, lines=None):
        """Format → Code (language): the selected lines become a code block."""
        lines = list(lines if lines is not None else self.selected_lines())
        for line in lines:
            self.set_line_style(line, "code", 0, checked=False)
        self.set_code_language(lang, lines)
        self.emit_style()
        self.emit("edited")

    def highlight_code(self):
        """Color keywords, strings, comments and numbers in code lines (display only)."""
        buffer = self.buffer
        table = buffer.get_tag_table()
        code = table.lookup("code")
        for line in range(buffer.get_line_count()):
            start, end, _with_break = self.line_bounds(line)
            for kind in SYNTAX_COLORS:
                buffer.remove_tag_by_name("syn-" + kind, start, end)
            if not start.has_tag(code):
                continue
            text = buffer.get_slice(start, end, True)
            base = start.get_offset()
            for begin, finish, kind in syntax.tokens(text, self.line_language(line)):
                buffer.apply_tag_by_name("syn-" + kind, buffer.get_iter_at_offset(base + begin), buffer.get_iter_at_offset(base + finish))

    def set_alignment(self, name, lines=None):
        """Align the selected lines left (None), centered or right, like Format → Text in Notes."""
        for line in (lines if lines is not None else self.selected_lines()):
            start, _end, with_break = self.line_bounds(line)
            for other in ALIGNMENTS:
                self.buffer.remove_tag_by_name("a-" + other, start, with_break)
            if name in ALIGNMENTS:
                self.buffer.apply_tag_by_name("a-" + name, start, with_break)
        self.emit_style()

    def toggle_inline(self, name):
        if any(name in group for group in EXCLUSIVE):
            self.set_highlight(name)
            return
        buffer = self.buffer
        bounds = buffer.get_selection_bounds()
        tag = buffer.get_tag_table().lookup(name)
        if not bounds:
            # No selection: switch the style for the next typed characters.
            current = self.typing_inline
            if current is None:
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
                before = cursor.copy()
                current = set()
                if before.backward_char():
                    current = {n for n in INLINE if before.has_tag(buffer.get_tag_table().lookup(n))}
            current = set(current)
            current.symmetric_difference_update({name})
            self.typing_inline = current
            self.emit("style-changed")
            return
        start, end = bounds
        everything = True
        probe = start.copy()
        while probe.compare(end) < 0:
            if not probe.has_tag(tag) and probe.get_char() not in ("\n", OBJECT):
                everything = False
                break
            probe.forward_char()
        if everything:
            buffer.remove_tag(tag, start, end)
        else:
            buffer.apply_tag(tag, start, end)
        self.emit_style()

    def active_inline(self):
        if self.typing_inline is not None:
            return set(self.typing_inline)
        buffer = self.buffer
        bounds = buffer.get_selection_bounds()
        probe = bounds[0] if bounds else buffer.get_iter_at_mark(buffer.get_insert())
        if not bounds:
            probe = probe.copy()
            if not probe.backward_char():
                return set()
        return {n for n in INLINE if probe.has_tag(buffer.get_tag_table().lookup(n))}

    def current_style(self):
        return self.line_style(self.current_line())

    def indent(self, direction):
        for line in self.selected_lines():
            style = self.line_style(line)
            if style not in LISTS:
                if direction > 0:
                    style = "bullet"
                else:
                    continue
            level = max(0, min(MAX_INDENT, self.line_level(line) + direction))
            self.set_line_style(line, style, level)
        self.emit_style()

    def toggle_checked(self, line):
        if self.line_style(line) != "check":
            return
        checked = not self.line_checked(line)
        self.set_line_style(line, "check", self.line_level(line), checked=checked)
        if checked and self.auto_sort_checked:
            self.sort_checked_block(line)
        self.on_changed(self.buffer)

    def toggle_checked_current(self):
        for line in self.selected_lines():
            self.toggle_checked(line)

    def sort_checked_block(self, line):
        """Move checked items to the end of their checklist."""
        blocks = self.to_blocks()
        # Find the checklist run containing the line.
        start = line
        while start > 0 and blocks[start - 1].get("t") == "check":
            start -= 1
        end = line
        while end + 1 < len(blocks) and blocks[end + 1].get("t") == "check":
            end += 1
        run = blocks[start:end + 1]
        run.sort(key=lambda block: bool(block.get("c")))
        blocks[start:end + 1] = run
        self.load_blocks(blocks, keep_cursor=True)

    def mark_links(self):
        buffer = self.get_buffer()
        start, end = buffer.get_bounds()
        buffer.remove_tag_by_name("link", start, end)
        # get_slice keeps the placeholder of images, so offsets match the buffer.
        for match in LINK.finditer(buffer.get_slice(start, end, True)):
            buffer.apply_tag_by_name("link", buffer.get_iter_at_offset(match.start()), buffer.get_iter_at_offset(match.end()))

    def link_at(self, x, y):
        """The web address under the pointer (widget coordinates), "n:<id>" for a
        link to a note, or None."""
        buffer_x, buffer_y = self.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y))
        found, iterator = self.get_iter_at_location(buffer_x, buffer_y)
        if found:
            for tag in iterator.get_tags():
                if model.link_target(tag.get_property("name")) or model.footnote_text(tag.get_property("name")) is not None:
                    return tag.get_property("name")
        tag = self.get_buffer().get_tag_table().lookup("link")
        if not found or not iterator.has_tag(tag):
            return None
        start, end = iterator.copy(), iterator.copy()
        if not start.starts_tag(tag):
            start.backward_to_tag_toggle(tag)
        end.forward_to_tag_toggle(tag)
        url = self.get_buffer().get_text(start, end, False)
        return "https://" + url if url.startswith("www.") else url   # limail://, mailto: … stay as they are

    def heading_at(self, x, y):
        """The heading the note link under the pointer leads to, or None: the note itself."""
        found, iterator = self.get_iter_at_location(*self.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y)))
        return next((heading for tag in iterator.get_tags() if (heading := model.heading_target(tag.get_property("name")))), None) if found else None

    # ========================================================
    # LINKS TO OTHER NOTES (">>")
    # ========================================================

    def recolor_accent_text(self):
        """After a light/dark switch: links, results, note links, mentions and footnotes in the new tone."""
        def recolor(tag, _data=None):
            name = tag.get_property("name") or ""
            if name == "link" or name.startswith(model.NOTE_LINK) or name.startswith(model.FOOTNOTE):
                tag.set_property("foreground-rgba", accent_text())
            elif name == "calc" or name.startswith(model.MENTION):
                tag.set_property("foreground-rgba", accent_text(strong=True))
            elif name in ("quote", "checked"):
                tag.set_property("foreground-rgba", quiet_text())
        self.buffer.get_tag_table().foreach(recolor, None)

    def note_link_tag(self, note_id):
        """One tag per linked note, named like the saved span ("n:<id>")."""
        table = self.buffer.get_tag_table()
        tag = table.lookup(model.NOTE_LINK + note_id)
        if tag is None:
            tag = Gtk.TextTag(name=model.NOTE_LINK + note_id)
            tag.set_property("foreground-rgba", accent_text())
            tag.set_property("underline", Pango.Underline.SINGLE)
            table.add(tag)
        return tag

    def heading_link_tag(self, name):
        """Lies on a note link that leads to a heading, named like the saved span ("nh:<text>"); the note link gives the looks."""
        table = self.buffer.get_tag_table()
        tag = table.lookup(name)
        if tag is None:
            tag = Gtk.TextTag(name=name)
            table.add(tag)
        return tag

    def mention_tag(self, user_id):
        """@-mentions: accent color, bold – named like the saved span ("m:<user id>")."""
        table = self.buffer.get_tag_table()
        tag = table.lookup(f"{model.MENTION}{user_id}")
        if tag is None:
            tag = Gtk.TextTag(name=f"{model.MENTION}{user_id}")
            tag.set_property("foreground-rgba", accent_text(strong=True))
            tag.set_property("weight", Pango.Weight.BOLD)
            table.add(tag)
        return tag

    # --- footnotes (Profi-Funktion) ---

    def footnote_tag(self, name):
        """A small raised number in the accent color, named like the saved span ("fn:<text>")."""
        table = self.buffer.get_tag_table()
        tag = table.lookup(name)
        if tag is None:
            tag = Gtk.TextTag(name=name)
            tag.set_property("rise", 5 * Pango.SCALE)
            tag.set_property("scale", 0.72)
            tag.set_property("weight", Pango.Weight.BOLD)
            tag.set_property("foreground-rgba", accent_text())
            table.add(tag)
        return tag

    def footnote_ranges(self):
        """[(start offset, end offset, span name)] of all footnote numbers, in reading order."""
        ranges = []
        probe = self.buffer.get_start_iter()
        while True:
            for tag in probe.get_toggled_tags(True):
                name = tag.get_property("name")
                if model.footnote_text(name) is not None:
                    finish = probe.copy()
                    finish.forward_to_tag_toggle(tag)
                    ranges.append((probe.get_offset(), finish.get_offset(), name))
            if not probe.forward_to_tag_toggle(None):
                break
        return sorted(ranges)

    def renumber_footnotes(self):
        """Footnote numbers follow the reading order (1, 2, 3 …) – after loading and every edit."""
        buffer = self.buffer
        ranges = self.footnote_ranges()
        changed = False
        for number, (start, end, name) in reversed(list(enumerate(ranges, 1))):
            begin, finish = buffer.get_iter_at_offset(start), buffer.get_iter_at_offset(end)
            if buffer.get_text(begin, finish, False) == str(number):
                continue
            changed = True
            self.loading = True
            buffer.delete(begin, finish)
            buffer.insert_with_tags(buffer.get_iter_at_offset(start), str(number), self.footnote_tag(name))
            self.loading = False
        texts = [model.footnote_text(name) for _start, _end, name in self.footnote_ranges()]
        if texts != getattr(self, "shown_footnotes", None):
            self.shown_footnotes = texts
            self.emit("footnotes-changed", texts)
        if changed:
            self.emit("edited")
        return False

    def insert_footnote(self, text):
        """Format → Fußnote: a number at the cursor, the text in the list under the note."""
        name = model.FOOTNOTE + text.strip()
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        self.loading = True
        buffer.insert_with_tags(cursor, "0", self.footnote_tag(name))
        self.loading = False
        self.renumber_footnotes()
        self.emit("edited")

    def edit_footnote(self, name):
        """A click on a footnote number: change its text or remove it."""
        dialog = Adw.AlertDialog(heading=_("Fußnote"), body=_("Erscheint unten in der Liste „Fußnoten und Quellen“ und im PDF."))
        entry = Gtk.Entry(text=model.footnote_text(name) or "", activates_default=True)
        dialog.set_extra_child(entry)
        dialog.add_response("delete", _("Entfernen"))
        dialog.add_response("cancel", _("Abbrechen"))
        dialog.add_response("save", _("Sichern"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")

        def answered(_dialog, response):
            ranges = [(a, b) for a, b, n in self.footnote_ranges() if n == name]
            if not ranges or response == "cancel":
                return
            start, end = ranges[0]
            buffer = self.buffer
            begin, finish = buffer.get_iter_at_offset(start), buffer.get_iter_at_offset(end)
            buffer.begin_user_action()
            if response == "delete":
                buffer.delete(begin, finish)
            elif entry.get_text().strip():
                buffer.remove_tag(self.footnote_tag(name), begin, finish)
                buffer.apply_tag(self.footnote_tag(model.FOOTNOTE + entry.get_text().strip()), begin, finish)
            buffer.end_user_action()
            self.renumber_footnotes()
            self.emit("edited")
        dialog.connect("response", answered)
        dialog.present(self.get_root())

    def span_tag(self, name):
        """The tag for a saved link span: note link, mention or footnote."""
        if model.footnote_text(name) is not None:
            return self.footnote_tag(name)
        if model.link_target(name):
            return self.note_link_tag(model.link_target(name))
        if model.heading_target(name):
            return self.heading_link_tag(name)
        return self.mention_tag(model.mention_target(name))

    def trim_note_links(self, start, end):
        """Typed text belongs to a note link only inside it, not at its edges."""
        names = set()
        probe = start.copy()
        while probe.compare(end) < 0:
            names.update(tag.get_property("name") for tag in probe.get_tags())
            probe.forward_char()
        for name in names:
            if model.footnote_text(name) is not None:
                # A footnote number never takes typed text (it is renumbered by itself).
                self.buffer.remove_tag(self.buffer.get_tag_table().lookup(name), start, end)
                continue
            if not model.link_target(name) and not model.heading_target(name) and model.mention_target(name) is None:
                continue
            tag = self.buffer.get_tag_table().lookup(name)
            before = start.copy()
            inside = before.backward_char() and before.has_tag(tag) and end.has_tag(tag)
            if not inside:
                self.buffer.remove_tag(tag, start, end)

    def pending_link_query(self):
        """The text typed after ">>" while the note choice is open (None: cursor left it)."""
        if not self.link_start:
            return None
        start = self.buffer.get_iter_at_mark(self.link_start)
        start.forward_chars(2 if self.link_kind == "note" else 1)
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        if cursor.compare(start) < 0 or cursor.get_line() != start.get_line():
            return None
        return self.buffer.get_text(start, cursor, False)

    def finish_link(self, note_id=None, title=None, heading=None):
        """Replace ">>" (and what was typed after it) with a link to the note,
        or just forget the pending ">>" when note_id is None."""
        mark = self.link_start
        self.link_start = None
        if mark is None:
            return
        buffer = self.buffer
        start = buffer.get_iter_at_mark(mark)
        buffer.delete_mark(mark)
        if note_id is None:
            return
        end = buffer.get_iter_at_mark(buffer.get_insert())
        if end.compare(start) < 0 or end.get_line() != start.get_line():
            end = start.copy()
            end.forward_chars(2 if self.link_kind == "note" else 1)
        offset = start.get_offset()
        if self.link_kind == "mention":
            title = "@" + title
        title = model.link_text(title, heading)
        tag = self.note_link_tag(note_id) if self.link_kind == "note" else self.mention_tag(note_id)
        buffer.begin_user_action()
        buffer.delete(start, end)
        buffer.insert(buffer.get_iter_at_offset(offset), title)
        buffer.apply_tag(tag, buffer.get_iter_at_offset(offset),
                         buffer.get_iter_at_offset(offset + len(title)))
        if heading:
            buffer.apply_tag(self.heading_link_tag(model.HEADING_LINK + heading), buffer.get_iter_at_offset(offset), buffer.get_iter_at_offset(offset + len(title)))
        after = buffer.get_iter_at_offset(offset + len(title))
        if after.get_char() == " ":
            after.forward_char()
            buffer.place_cursor(after)
        else:
            buffer.place_cursor(after)
            buffer.insert_at_cursor(" ")
        buffer.end_user_action()
        self.grab_focus()

    def insert_calculation(self, mark):
        buffer = self.buffer
        at = buffer.get_iter_at_mark(mark)
        buffer.delete_mark(mark)
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        if not at.equal(cursor) or not at.ends_line():
            return False  # typing went on meanwhile
        line = at.get_line()
        start = buffer.get_iter_at_line(line)[1]
        text = buffer.get_text(start, at, False)
        earlier = [buffer.get_text(*self.line_bounds(number)[:2], False) for number in range(line)]
        result = calc.result_for(text, earlier)
        if result is None:
            return False
        if text[:-1].endswith(" "):
            result = " " + result
        offset = at.get_offset()
        buffer.insert(at, result)
        buffer.apply_tag_by_name("calc", buffer.get_iter_at_offset(offset), buffer.get_iter_at_offset(offset + len(result)))
        return False

    def start_link(self):
        """Ctrl+K: like typing ">>" – choose a note to link to."""
        if not self.get_editable():
            return
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        before = cursor.copy()
        if not cursor.starts_line() and before.backward_char() and before.get_char() not in (" ", OBJECT):
            self.buffer.insert_at_cursor(" ")
        self.buffer.insert_at_cursor(">")
        self.buffer.insert_at_cursor(">")

    def move_line(self, direction):
        """Swap the line with the cursor with the one above (-1) or below (+1)."""
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        column = cursor.get_line_offset()
        blocks = self.to_blocks()
        target = line + direction
        # The title line stays on top.
        if line >= len(blocks) or target < 1 or target >= len(blocks) or line < 1:
            return
        blocks[line], blocks[target] = blocks[target], blocks[line]
        self.load_blocks(blocks)
        moved = buffer.get_iter_at_line(target)[1]
        moved.set_line_offset(min(column, max(0, moved.get_chars_in_line() - 1)) if moved.get_chars_in_line() else 0)
        buffer.place_cursor(moved)
        self.scroll_mark_onscreen(buffer.get_insert())
        self.on_changed(buffer)

    # ========================================================
    # COLLAPSIBLE SECTIONS (like Apple: headings fold their content)
    # ========================================================

    def mark_changed(self, lines):
        """Highlight the given lines (changes by someone else) until the note is loaded again."""
        buffer = self.buffer
        for line in lines:
            if line < buffer.get_line_count():
                start, _end, with_break = self.line_bounds(line)
                buffer.apply_tag_by_name("changed", start, with_break)

    def is_collapsed(self, line):
        start = self.buffer.get_iter_at_line(line)[1]
        return start.has_tag(self.buffer.get_tag_table().lookup("collapsed")) and (self.line_style(line) in FOLDABLE and self.has_text(line) or self.foldable_box(line))

    def hint_kind(self, line):
        """The kind of note box the line is in, or None. A picture or a table is never part of one."""
        if self.buffer.get_iter_at_line(line)[1].get_child_anchor() is not None:
            return None
        style = self.line_style(line)
        return style if style in hints.KINDS else None

    def box_begins(self, line):
        kind = self.hint_kind(line)
        return kind is not None and (line == 0 or self.hint_kind(line - 1) != kind)

    def foldable_box(self, line):
        """The first line of a note box of at least two lines; empty, it cannot be collapsed (like a heading)."""
        return self.box_begins(line) and self.has_text(line) and line + 1 < self.buffer.get_line_count() and self.hint_kind(line + 1) == self.hint_kind(line)

    def boxes(self):
        """The note boxes: [(first line, last line)] – found by their tags, so a note without any costs nothing."""
        found = set()
        table, (start, end) = self.buffer.get_tag_table(), self.buffer.get_bounds()
        for kind in hints.KINDS:
            tag, at = table.lookup(kind), start.copy()
            while at.has_tag(tag) or at.forward_to_tag_toggle(tag):
                if at.is_end():
                    break
                stop = at.copy()
                stop.forward_to_tag_toggle(tag)
                found.update(range(at.get_line(), stop.get_line() + 1))
                at = stop
        found.add(end.get_line())          # an empty last line has no tag yet
        kinds = {line: kind for line in sorted(found) if (kind := self.hint_kind(line))}
        boxes = []
        for line, kind in kinds.items():
            if boxes and boxes[-1][1] == line - 1 and kinds[line - 1] == kind:
                boxes[-1][1] = line
            else:
                boxes.append([line, line])
        return [tuple(box) for box in boxes]

    def has_text(self, line):
        """A heading or the first line of a note box without text is never collapsed: nobody would find what is below it (5778ce09, the same on Android)."""
        return bool(self.buffer.get_text(*self.line_bounds(line)[:2], True).replace(OBJECT, "").strip())

    def section_end(self, line):
        """Last line belonging to the section of the heading or the note box on line (line itself if empty)."""
        if self.box_begins(line):
            kind, last = self.hint_kind(line), line
            while last + 1 < self.buffer.get_line_count() and self.hint_kind(last + 1) == kind:
                last += 1
            return last
        rank = FOLDABLE.get(self.line_style(line))
        if rank is None:
            return line
        last = line
        for other in range(line + 1, self.buffer.get_line_count()):
            other_rank = RANKS.get(self.line_style(other))
            if other_rank is not None and other_rank <= rank:
                break
            last = other
        # Trailing empty lines stay visible (room to type below a collapsed section).
        while last > line and not self.buffer.get_text(*self.line_bounds(last)[:2], True).strip():
            last -= 1
        return last

    def outline(self):
        """The headings of the note, also those in collapsed sections: [(line, 0 title … 2 subheading, text)] – none if there is only the title."""
        found = []
        for line in range(self.buffer.get_line_count()):
            rank = RANKS.get(self.line_style(line))
            if rank is not None:
                start, end, _w = self.line_bounds(line)
                if text := self.buffer.get_text(start, end, True).replace("\ufffc", "").strip():
                    found.append((line, rank, text))
        return found if any(rank for _line, rank, _text in found) else []

    def show_heading(self, line):
        """Put the cursor at this heading of outline(), at the top of the window; the collapsed sections around it open."""
        for above in range(line):
            if self.is_collapsed(above) and self.section_end(above) >= line:
                self.toggle_fold(above)
        self.buffer.place_cursor(self.line_bounds(line)[1])
        self.grab_focus()

        seen, rounds = [], iter(range(40))

        def move():
            """Again until nothing changes any more: a note just opened gets the height of its lines bit by bit, at first there is nowhere to scroll to."""
            scroller = self.get_ancestor(Gtk.ScrolledWindow)
            if scroller is None or self.current_line() != line:
                return False                # closed, or they are somewhere else by now
            place = self.get_iter_location(self.buffer.get_iter_at_line(line)[1])
            _x, y = self.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, place.x, place.y)
            found, point = self.compute_point(scroller.get_child(), Graphene.Point().init(0, y))
            scroll = scroller.get_vadjustment()
            if found:
                scroll.set_value(min(scroll.get_value() + point.y - 12, scroll.get_upper() - scroll.get_page_size()))
            seen.append((round(scroll.get_value()), round(scroll.get_upper())))
            return next(rounds, None) is not None and (len(seen) < 4 or len(set(seen[-4:])) > 1)
        GLib.timeout_add(60, move)          # opened sections are laid out first

    def toggle_fold(self, line):
        start, _end, with_break = self.line_bounds(line)
        if self.is_collapsed(line):
            self.buffer.remove_tag_by_name("collapsed", start, with_break)
        elif self.has_text(line):
            self.buffer.apply_tag_by_name("collapsed", start, with_break)
            # The cursor must not stay hidden inside the section.
            cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_line()
            if line < cursor <= self.section_end(line):
                _s, end, _w = self.line_bounds(line)
                self.buffer.place_cursor(end)
        self.refold()
        self.on_changed(self.buffer)

    def seen_in(self, first, last):
        """Whether text in the lines first to last is to be seen right now."""
        folded = self.buffer.get_tag_table().lookup("folded")
        at, end = self.buffer.get_iter_at_line(first)[1], self.line_bounds(last)[1]
        while at.compare(end) < 0:
            stop = at.copy()
            if not stop.forward_to_tag_toggle(folded) or stop.compare(end) > 0:
                stop = end.copy()
            if not at.has_tag(folded) and self.buffer.get_text(at, stop, True).strip():
                return True
            at = stop
        return False

    def refold(self, editing=False):
        """Hide the content of collapsed sections and note boxes: whole lines including their line break
        (GTK lays out each buffer line on its own, a visible break would leave an empty row)."""
        buffer = self.buffer
        start, end = buffer.get_bounds()
        collapsed = buffer.get_tag_table().lookup("collapsed")
        if editing:
            # c8d4b53b: what one sees and works on never vanishes – the section it got into opens. Before anything is hidden anew.
            for line in range(buffer.get_line_count()):
                if buffer.get_iter_at_line(line)[1].has_tag(collapsed) and self.is_collapsed(line):
                    last = self.section_end(line)
                    if last > line and self.seen_in(line + 1, last):
                        first, _end, with_break = self.line_bounds(line)
                        buffer.remove_tag(collapsed, first, with_break)
        start, end = buffer.get_bounds()
        buffer.remove_tag_by_name("folded", start, end)
        line = 0
        while line < buffer.get_line_count():
            first = buffer.get_iter_at_line(line)[1]
            if first.has_tag(collapsed) and not self.has_text(line):
                buffer.remove_tag(collapsed, first, self.line_bounds(line)[2])          # for good: typed anew it stays open
            elif first.has_tag(collapsed) and self.is_collapsed(line):
                last = self.section_end(line)
                if last > line:
                    hide_from = buffer.get_iter_at_line(line + 1)[1]
                    _s, _e, hide_to = self.line_bounds(last)
                    buffer.apply_tag_by_name("folded", hide_from, hide_to)
                    line = last
            line += 1
        # Room above the first and below the last line of a note box that is to be seen.
        for name in ("box-first", "box-last"):
            buffer.remove_tag_by_name(name, start, end)
        for first, last in self.boxes():
            for name, edge in (("box-first", first), ("box-last", first if self.is_collapsed(first) else last)):
                from_, _e, to = self.line_bounds(edge)
                buffer.apply_tag_by_name(name, from_, to)
        self.queue_draw()

    def draw_boxes(self, cr, first, last):
        """The note boxes behind the lines from first to last."""
        dark = Adw.StyleManager.get_default().get_dark()
        folded = self.buffer.get_tag_table().lookup("folded")
        x, width = self.get_left_margin(), self.get_width() - self.get_left_margin() - self.get_right_margin()
        for begin, end in self.boxes():
            start = self.buffer.get_iter_at_line(begin)[1]
            if end < first or begin > last or start.has_tag(folded):
                continue
            kind = self.hint_kind(begin)
            top, height = self.get_line_yrange(start)
            if not self.is_collapsed(begin):
                y, more = self.get_line_yrange(self.buffer.get_iter_at_line(end)[1])
                height = y + more - top
            cr.set_source_rgba(*hints.ground(kind, dark))
            hints.box(cr, x, top + BOX_GAP, width, height - 2 * BOX_GAP, True, True)
            cr.fill()
            location = self.get_iter_location(start)
            center_y = location.y + location.height / 2
            hints.draw(cr, kind, x + 17, center_y, 9, dark)
            if end > begin and self.has_text(begin):
                self.draw_chevron(cr, begin, None, x + 36, hints.color(kind, dark))

    def draw_chevron(self, cr, line, color, x=None, tone=ACCENT):
        start = self.buffer.get_iter_at_line(line)[1]
        location = self.get_iter_location(start)
        center_y = location.y + location.height / 2
        x = self.get_left_margin() - 16 if x is None else x
        cr.set_source_rgba(*tone, 1.0)
        cr.set_line_width(1.8)
        if self.is_collapsed(line):  # ›
            cr.move_to(x - 2, center_y - 5)
            cr.line_to(x + 3, center_y)
            cr.line_to(x - 2, center_y + 5)
        else:  # ⌄
            cr.move_to(x - 5, center_y - 2)
            cr.line_to(x, center_y + 3)
            cr.line_to(x + 5, center_y - 2)
        cr.stroke()

    def cursor_rect(self):
        """Where the cursor is, in widget coordinates (for the note choice popover)."""
        location = self.get_iter_location(self.buffer.get_iter_at_mark(self.buffer.get_insert()))
        x, y = self.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, location.x, location.y)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = x, y, max(1, location.width), location.height
        return rect

    def on_motion(self, _controller, x, y):
        self.set_cursor_from_name("pointer" if self.link_at(x, y) else "text")

    def on_click(self, gesture, n_press, x, y):
        """Clicks on a check circle toggle the item; a click on a web address opens it."""
        url = self.link_at(x, y) if n_press == 1 else None
        if url:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            if model.footnote_text(url) is not None:
                self.edit_footnote(url)
            elif model.link_target(url):
                self.emit("open-note", model.link_target(url), self.heading_at(x, y) or "")
            else:
                open_link(self, url)
            return
        buffer_x, buffer_y = self.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y))
        found, iterator = self.get_iter_at_location(buffer_x, buffer_y)
        if not found:
            over, iterator, _trailing = self.get_iter_at_position(buffer_x, buffer_y)
        line = iterator.get_line()
        if self.line_style(line) in FOLDABLE and buffer_x < self.get_left_margin() and self.section_end(line) > line:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.toggle_fold(line)
            return
        if self.foldable_box(line) and buffer_x < self.get_left_margin() + BOX_MARGIN:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.toggle_fold(line)
            return
        if self.line_style(line) != "check":
            return
        marker_x = self.marker_x(line)
        if marker_x - 14 <= buffer_x <= marker_x + 12:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.toggle_checked(line)

    # ========================================================
    # DRAWING THE LIST MARKERS
    # ========================================================

    def marker_x(self, line):
        return self.get_left_margin() + LIST_MARGIN - 16 + INDENT * self.line_level(line)

    def list_numbers(self, first, last):
        """Numbers of the "1." list lines from first to last. Counting starts at the top of the numbered
        run that first lies in, not at the top of the note: every drawn frame walked the whole note
        (card b9046682)."""
        top = first
        while top > 0 and self.line_style(top - 1) in LISTS:
            top -= 1
        numbers, counter = {}, {}
        for line in range(top, last + 1):
            style = self.line_style(line)
            if style == "number":
                level = self.line_level(line)
                counter[level] = counter.get(level, 0) + 1
                for deeper in [key for key in counter if key > level]:
                    del counter[deeper]
                numbers[line] = counter[level]
            elif style not in LISTS:
                counter = {}
        return numbers

    def has_section_body(self, line):
        """Whether the heading on line has text below it to fold – section_end(line) > line, but
        stopping at the first such line instead of walking the whole section on every frame."""
        rank = FOLDABLE.get(self.line_style(line))
        if rank is None or not self.has_text(line):
            return False
        for other in range(line + 1, self.buffer.get_line_count()):
            other_rank = RANKS.get(self.line_style(other))
            if other_rank is not None and other_rank <= rank:
                return False
            if self.buffer.get_text(*self.line_bounds(other)[:2], True).strip():
                return True
        return False

    def do_snapshot_layer(self, layer, snapshot):
        visible = self.get_visible_rect()
        if layer == Gtk.TextViewLayer.BELOW_TEXT:
            boxes = snapshot.append_cairo(Graphene.Rect().init(visible.x, visible.y, visible.width, visible.height))
            self.draw_boxes(boxes, self.get_line_at_y(visible.y)[0].get_line(), self.get_line_at_y(visible.y + visible.height)[0].get_line())
            return
        if layer != Gtk.TextViewLayer.ABOVE_TEXT:
            return
        first = self.get_line_at_y(visible.y)[0].get_line()
        last = self.get_line_at_y(visible.y + visible.height)[0].get_line()

        color = self.get_color()
        numbers = self.list_numbers(first, last)

        cr = snapshot.append_cairo(Graphene.Rect().init(visible.x, visible.y, visible.width, visible.height))
        folded = self.buffer.get_tag_table().lookup("folded")
        for line in range(first, last + 1):
            if self.buffer.get_iter_at_line(line)[1].has_tag(folded):
                continue  # inside a collapsed section
            if self.line_style(line) in FOLDABLE and self.has_section_body(line):
                self.draw_chevron(cr, line, color)
                continue
            if self.is_divider(line):
                start = self.buffer.get_iter_at_line(line)[1]
                location = self.get_iter_location(start)
                cr.set_source_rgba(color.red, color.green, color.blue, 0.22)
                cr.rectangle(self.get_left_margin(), location.y + location.height / 2,
                             self.get_width() - self.get_left_margin() - self.get_right_margin(), 1)
                cr.fill()
                continue
            style = self.line_style(line)
            if style not in LISTS:
                continue
            start = self.buffer.get_iter_at_line(line)[1]
            location = self.get_iter_location(start)
            y_top, height = self.get_line_yrange(start)
            # Center on the first display line of the paragraph.
            center_y = location.y + location.height / 2
            x = self.marker_x(line)
            cr.set_source_rgba(color.red, color.green, color.blue, 0.85)
            if style == "check":
                checked = self.line_checked(line)
                radius = 8
                cr.arc(x, center_y, radius, 0, 2 * math.pi)
                if checked:
                    cr.set_source_rgb(*ACCENT)
                    cr.fill()
                    cr.set_source_rgb(1, 1, 1)
                    cr.set_line_width(1.8)
                    cr.move_to(x - 3.8, center_y + 0.2)
                    cr.line_to(x - 1, center_y + 3)
                    cr.line_to(x + 4, center_y - 3)
                    cr.stroke()
                else:
                    cr.set_source_rgba(color.red, color.green, color.blue, 0.45)
                    cr.set_line_width(1.3)
                    cr.stroke()
            elif style == "bullet":
                cr.arc(x, center_y, 2.8, 0, 2 * math.pi)
                cr.fill()
            elif style == "dash":
                cr.set_line_width(1.5)
                cr.move_to(x - 5, center_y)
                cr.line_to(x + 3, center_y)
                cr.stroke()
            elif style == "number":
                layout = self.create_pango_layout(f"{numbers.get(line, 1)}.")
                _ink, logical = layout.get_pixel_extents()
                cr.move_to(x + 4 - logical.width, center_y - logical.height / 2)
                from gi.repository import PangoCairo
                PangoCairo.show_layout(cr, layout)

    # ========================================================
    # LOADING AND SAVING
    # ========================================================

    def load_blocks(self, blocks, keep_cursor=False):
        buffer = self.buffer
        offset = buffer.get_iter_at_mark(buffer.get_insert()).get_offset() if keep_cursor else 0
        self.player.stop()
        self.loading = True
        buffer.begin_irreversible_action()
        for anchor in list(self.anchors):
            pass
        self.anchors = {}
        buffer.set_text("", 0)
        if not blocks:
            blocks = [{"t": "title", "x": ""}]
        for index, block in enumerate(blocks):
            kind = block.get("t", "body")
            end = buffer.get_end_iter()
            line_start_offset = end.get_offset()
            if kind == "image":
                anchor = buffer.create_child_anchor(end)
                self.add_image(anchor, block.get("f"), block.get("w"))
            elif kind == "divider":
                self.add_divider(buffer.create_child_anchor(end))
            elif kind in ("file", "link"):
                self.add_file(buffer.create_child_anchor(end), block)
            elif kind == "table":
                self.add_table(buffer.create_child_anchor(end), block)
            elif kind == "math":
                self.add_math(buffer.create_child_anchor(end), block.get("x", ""))
            else:
                block = model.refresh_note_links(block, self.note_title, self.user_name)
                text = block.get("x", "")
                buffer.insert(end, text)
                base = line_start_offset
                for span in block.get("s", []):
                    try:
                        start_offset, end_offset, name = span
                    except ValueError:
                        continue
                    if (name in INLINE or model.link_target(name) or model.heading_target(name) or model.mention_target(name) is not None
                            or model.footnote_text(name) is not None):
                        if name not in INLINE:
                            self.span_tag(name)
                        buffer.apply_tag_by_name(
                            name,
                            buffer.get_iter_at_offset(base + int(start_offset)),
                            buffer.get_iter_at_offset(base + min(int(end_offset), len(text))),
                        )
            if index < len(blocks) - 1:
                buffer.insert(buffer.get_end_iter(), "\n")
            line = buffer.get_line_count() - 1 if index == len(blocks) - 1 else buffer.get_line_count() - 2
            style = kind if kind in PARAGRAPHS else "body"
            self.set_line_style(line, style, int(block.get("l", 0)), checked=bool(block.get("c")))
            if kind in ("image", "divider", "file", "link", "table", "math"):
                start, _end, with_break = self.line_bounds(line)
                buffer.apply_tag_by_name("image", start, with_break)
            if kind == "math":
                self.set_alignment("center", [line])
            if block.get("a") in ALIGNMENTS:
                self.set_alignment(block["a"], [line])
            if kind == "code" and block.get("lang") in syntax.LANGUAGES:
                self.set_code_language(block["lang"], [line])
            if (kind in FOLDABLE or kind in hints.KINDS) and block.get("z"):
                start, _end, with_break = self.line_bounds(line)
                buffer.apply_tag_by_name("collapsed", start, with_break)
        buffer.end_irreversible_action()
        self.loading = False
        self.highlight_code()
        self.renumber_footnotes()
        self.mark_links()
        self.refold()
        cursor = buffer.get_iter_at_offset(min(offset, buffer.get_char_count()))
        buffer.place_cursor(cursor)
        self.queue_draw()
        # GTK measures the new text lazily and can keep the old height (the last lines were cut
        # off until the window changed) – re-measure once the layout has settled.
        GLib.idle_add(lambda: self.queue_resize() and False)

    def to_blocks(self):
        buffer = self.buffer
        blocks = []
        names = self.span_names()  # once, not per line
        for line in range(buffer.get_line_count()):
            start, end, _with_break = self.line_bounds(line)
            anchor = start.get_child_anchor()
            if anchor is not None and anchor in self.anchors:
                image = self.anchors[anchor]
                if image.get("table"):
                    blocks.append(model.table_block(image["table"].rows()))
                elif "math" in image:
                    blocks.append({"t": "math", "x": image["math"]})
                elif image.get("attachment"):
                    blocks.append(dict(image["attachment"]))
                else:
                    blocks.append({"t": "divider"} if image.get("divider")
                                  else {"t": "image", "f": image["file"], "w": image.get("width")})
                # Text that ended up next to a divider or photo is kept as a line of its own.
                extra = buffer.get_text(start, end, False).replace(OBJECT, "")
                if extra.strip():
                    blocks.append({"t": "body", "x": extra})
                continue
            text = buffer.get_text(start, end, True).replace(OBJECT, "")
            block = {"t": self.line_style(line), "x": text}
            level = self.line_level(line)
            if level:
                block["l"] = level
            if block["t"] == "check":
                block["c"] = self.line_checked(line)
            if self.is_collapsed(line):
                block["z"] = True
            if self.line_alignment(line):
                block["a"] = self.line_alignment(line)
            if block["t"] == "code" and self.line_language(line):
                block["lang"] = self.line_language(line)
            spans = self.spans(start, end, names)
            if spans:
                block["s"] = spans
            blocks.append(block)
        # Drop trailing empty body lines.
        while len(blocks) > 1 and blocks[-1]["t"] == "body" and not blocks[-1].get("x"):
            blocks.pop()
        return blocks

    def span_names(self):
        """Names of all tags that are saved as spans: inline styles plus note links, mentions, footnotes."""
        names = set(INLINE)
        self.buffer.get_tag_table().foreach(lambda tag: names.add(tag.get_property("name"))
                                            if model.link_target(tag.get_property("name")) or model.heading_target(tag.get_property("name"))
                                            or model.mention_target(tag.get_property("name")) is not None
                                            or model.footnote_text(tag.get_property("name")) is not None else None)
        return names

    def spans(self, start, end, names=None):
        """[start, end, name] of the saved styles in one line – one pass over the tag toggles (the old
        per-tag search over the whole tag table made saving a long note take seconds, card b9046682)."""
        names = names if names is not None else self.span_names()
        base = start.get_offset()
        result = []
        opened = {}
        for tag in start.get_tags():
            if tag.get_property("name") in names:
                opened[tag.get_property("name")] = base
        probe = start.copy()
        while probe.forward_to_tag_toggle(None) and probe.compare(end) < 0:
            offset = probe.get_offset()
            for tag in probe.get_toggled_tags(False):
                name = tag.get_property("name")
                if name in opened:
                    begin = opened.pop(name)
                    if offset > begin:
                        result.append([begin - base, offset - base, name])
            for tag in probe.get_toggled_tags(True):
                name = tag.get_property("name")
                if name in names:
                    opened[name] = offset
        for name, begin in opened.items():
            if end.get_offset() > begin:
                result.append([begin - base, end.get_offset() - base, name])
        return sorted(result)

    # ========================================================
    # IMAGES
    # ========================================================

    def add_image(self, anchor, file_id, width=None):
        picture = Gtk.Picture()
        picture.set_can_shrink(True)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.add_css_class("note-image")
        self.wish_size(picture, 360, 220)
        self.anchors[anchor] = {"file": file_id, "width": width, "picture": picture}
        self.add_child_at_anchor(picture, anchor)
        # A click opens the picture in the quick look instead of putting the cursor before it (900036dc).
        click = Gtk.GestureClick()
        click.connect("released", lambda gesture, *_args: (gesture.set_state(Gtk.EventSequenceState.CLAIMED),
                                                           self.emit("open-file", {"t": "image", "f": file_id, "n": "Bild", "m": "image/*"})))
        picture.add_controller(click)
        picture.set_cursor_from_name("zoom-in")
        picture.set_tooltip_text(_("Ansehen"))
        if self.image_loader and file_id:
            def load():
                try:
                    path = self.image_loader(file_id)
                except Exception as error:
                    print("LiNotes: Bild nicht geladen:", error)
                    return
                GLib.idle_add(self.show_image, picture, str(path))
            threading.Thread(target=load, daemon=True).start()

    def show_image(self, picture, path):
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        except GLib.Error:
            return False
        # Handyfotos sind oft quer gespeichert, die Drehung steht im EXIF.
        pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
        width = min(520, pixbuf.get_width())
        height = int(pixbuf.get_height() * width / max(1, pixbuf.get_width()))
        self.wish_size(picture, width, height)
        picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        return False

    def add_divider(self, anchor):
        """A divider is an object on a line of its own (like an image); the line is drawn
        across the editor in do_snapshot_layer."""
        spacer = Gtk.Box()
        spacer.set_size_request(1, 14)
        self.anchors[anchor] = {"divider": True, "picture": spacer}
        self.add_child_at_anchor(spacer, anchor)

    def is_divider(self, line):
        anchor = self.buffer.get_iter_at_line(line)[1].get_child_anchor()
        return anchor is not None and self.anchors.get(anchor, {}).get("divider", False)

    def insert_divider(self):
        self.insert_image(None, divider=True)

    def insert_file(self, block):
        """Attach a file (block {"t": "file", "f", "n", "m", "b"}) on a line of its own."""
        self.insert_image(None, attachment=block)

    # ========================================================
    # LINK PREVIEWS (web address alone on a line → card)
    # ========================================================

    def check_link_lines(self, first_line, last_line, text):
        """After Enter (or pasting a lone address): every finished line that is just a web address."""
        lines = range(first_line, last_line) if "\n" in text else ([first_line] if linkpreview.lone_url(text) else [])
        for number in lines:
            start, end, _with_break = self.line_bounds(number)
            if start.get_child_anchor() is not None:
                continue
            url = linkpreview.lone_url(self.buffer.get_text(start, end, False))
            if url:
                GLib.idle_add(lambda url=url: self.emit("link-line", url) and False)

    def replace_url_line(self, url, block):
        """The line that still holds only `url` becomes the preview card; the cursor stays where it is."""
        buffer = self.buffer
        for number in range(buffer.get_line_count()):
            start, end, _with_break = self.line_bounds(number)
            if start.get_child_anchor() is None and buffer.get_text(start, end, False).strip() == url:
                break
        else:
            return False
        cursor = buffer.create_mark(None, buffer.get_iter_at_mark(buffer.get_insert()), False)
        buffer.begin_user_action()
        buffer.delete(start, end)
        buffer.place_cursor(buffer.get_iter_at_line(number)[1])
        self.insert_image(None, attachment=block)
        # insert_image leaves an empty line after the card – it replaces the old one.
        after = buffer.get_iter_at_line(number + 1)[1]
        following = after.copy()
        if following.forward_line() and not buffer.get_text(after, following, False).strip("\n"):
            buffer.delete(after, following)
        buffer.end_user_action()
        buffer.place_cursor(buffer.get_iter_at_mark(cursor))
        buffer.delete_mark(cursor)
        self.emit("edited")
        return True

    def unlink_preview(self, anchor):
        """Back to the plain address (right click → "Nur als Adresse")."""
        entry = self.anchors.get(anchor)
        if not entry or not entry.get("attachment"):
            return
        url = entry["attachment"].get("u") or entry["attachment"].get("x") or ""
        buffer = self.buffer
        start = buffer.get_iter_at_child_anchor(anchor)
        end = start.copy()
        end.forward_char()
        buffer.begin_user_action()
        buffer.remove_tag_by_name("image", start, end)
        del self.anchors[anchor]
        buffer.delete(start, end)
        # Inserted as "loading", or the lone address would right away ask for a preview again.
        self.loading = True
        buffer.insert(buffer.get_iter_at_offset(start.get_offset()), url)
        self.loading = False
        buffer.end_user_action()
        self.mark_links()
        self.emit("edited")

    def add_link(self, anchor, block):
        """A preview card like Apple's: picture, title, domain; a click opens the page."""
        card = Gtk.Box(spacing=12, css_classes=["file-card", "link-card"])
        self.wish_size(card, 360)
        thumb = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, css_classes=["link-thumb"])
        thumb.set_size_request(72, 72)
        icon = Gtk.Image(icon_name="web-browser-symbolic", pixel_size=32, css_classes=["dim-label"])
        holder = Gtk.Stack(valign=Gtk.Align.CENTER)
        holder.add_named(icon, "icon")
        holder.add_named(thumb, "picture")
        card.append(holder)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True, spacing=2)
        leads_to = linkpreview.leads_to(block)
        text.append(Gtk.Label(label=block.get("n") or leads_to, xalign=0, wrap=True, lines=2,
                              ellipsize=Pango.EllipsizeMode.END, max_width_chars=40, css_classes=["heading"]))
        if block.get("ds"):
            text.append(Gtk.Label(label=block["ds"], xalign=0, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END,
                                  max_width_chars=48, css_classes=["caption"]))
        text.append(Gtk.Label(label=leads_to, xalign=0,
                              css_classes=["dim-label", "caption"]))
        card.append(text)
        url = block.get("u") or block.get("x") or ""
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: open_link(self, url))
        card.add_controller(click)
        menu = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)

        def pressed(gesture, _n, x, y):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            popover = Gtk.Popover()
            plain = Gtk.Button(label=_("Nur als Adresse zeigen"), css_classes=["flat"])
            plain.connect("clicked", lambda _b: (popover.popdown(), GLib.idle_add(lambda: self.unlink_preview(anchor) and False)))
            popover.set_child(plain)
            popover.set_parent(card)
            popover.connect("closed", lambda p: GLib.idle_add(lambda: p.unparent() and False))
            popover.popup()
        menu.connect("pressed", pressed)
        card.add_controller(menu)
        card.set_cursor_from_name("pointer")
        card.set_tooltip_text(url)
        self.anchors[anchor] = {"attachment": dict(block), "picture": card}
        self.add_child_at_anchor(card, anchor)
        if self.image_loader and block.get("f"):
            def load():
                try:
                    texture = Gdk.Texture.new_from_filename(str(self.image_loader(block["f"])))
                except Exception:
                    return
                GLib.idle_add(lambda: (thumb.set_paintable(texture), holder.set_visible_child_name("picture")) and False)
            threading.Thread(target=load, daemon=True).start()

    def add_file(self, anchor, block):
        """A file as a card like in Notes: preview (first PDF page) or type icon, name, size."""
        if block.get("t") == "link":
            self.add_link(anchor, block)
            return
        if audio.is_audio(block):
            self.add_recording(anchor, block)
            return
        card = Gtk.Box(spacing=12, css_classes=["file-card"])
        self.wish_size(card, 360)
        preview = Gtk.Image.new_from_gicon(Gio.content_type_get_icon(Gio.content_type_from_mime_type(block.get("m") or "")
                                                                     or "application/octet-stream"))
        preview.set_pixel_size(40)
        holder = Gtk.Box(css_classes=["file-preview"], valign=Gtk.Align.CENTER)
        holder.append(preview)
        card.append(holder)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        text.append(Gtk.Label(label=block.get("n") or _("Datei"), xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=40,
                              css_classes=["heading"]))
        text.append(Gtk.Label(label=file_details(block), xalign=0, css_classes=["dim-label", "caption"]))
        card.append(text)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: self.emit("open-file", dict(block)))
        card.add_controller(click)
        card.set_cursor_from_name("pointer")
        card.set_tooltip_text(_("Öffnen"))
        self.anchors[anchor] = {"attachment": dict(block), "picture": card}
        self.add_child_at_anchor(card, anchor)
        if (block.get("m") == "application/pdf") and self.image_loader and block.get("f"):
            def render():
                try:
                    png = pdf_first_page(self.image_loader(block["f"]))
                except Exception as error:
                    print("LiNotes: PDF-Vorschau nicht möglich:", error)
                    return
                if png:
                    GLib.idle_add(lambda: (preview.set_from_file(str(png)), preview.set_pixel_size(64)) and False)
            threading.Thread(target=render, daemon=True).start()

    def add_recording(self, anchor, block):
        """A recording as a message bubble like a voice message in Apple's Messages (the choice of
        five designs, 900036dc): play/pause, the recording's waveform (a click jumps there) and its
        length. A click anywhere on the bubble plays or pauses – the cursor stays where it is."""
        title, subtitle = audio.recording_label(block)
        bubble = Gtk.Box(spacing=10, css_classes=["audio-bubble"], halign=Gtk.Align.START,
                         tooltip_text=" · ".join(part for part in (title, subtitle) if part))
        button = Gtk.Button(icon_name="media-playback-start-symbolic", css_classes=["circular", "audio-bubble-play"],
                            valign=Gtk.Align.CENTER, tooltip_text=_("Abspielen"))
        bubble.append(button)
        wave = Gtk.DrawingArea(content_width=audio.BARS * 5, content_height=28, valign=Gtk.Align.CENTER)
        wave.set_cursor_from_name("pointer")
        bubble.append(wave)
        length = float(block.get("d") or LENGTHS.get(block.get("f")) or 0)
        length_text = lambda: audio.duration_text(length) if length else ""          # noqa: E731 – unknown is not 0:00
        time_label = Gtk.Label(label=length_text(), css_classes=["audio-bubble-time", "numeric"], width_chars=4, xalign=1)
        bubble.append(time_label)
        state = {"timer": None, "fraction": 0.0, "peaks": WAVEFORMS.get(block.get("f")), "pending": None}

        def draw(widget, cr, width, height):
            color = widget.get_color()
            peaks = state["peaks"] or [0.08] * audio.BARS
            step = width / len(peaks)
            for index, value in enumerate(peaks):
                played = (index + 0.5) / len(peaks) <= state["fraction"]
                cr.set_source_rgba(color.red, color.green, color.blue, 1.0 if played else 0.45)
                bar = max(3.0, value * height)
                x = index * step + (step - 3) / 2
                cr.move_to(x + 1.5, (height - bar) / 2 + 1.5)
                cr.line_to(x + 1.5, (height + bar) / 2 - 1.5)
                cr.set_line_width(3)
                cr.set_line_cap(1)
                cr.stroke()
        wave.set_draw_func(draw)

        def refresh():
            if self.player.on_state is not show:
                return False
            total = self.player.duration() or length
            position = self.player.position()
            state["fraction"] = position / total if total else 0.0
            time_label.set_label(audio.duration_text(max(0.0, total - position)))
            wave.queue_draw()
            return True

        def show(playing):
            loaded = playing in ("playing", "paused")
            running = playing == "playing"
            button.set_icon_name("media-playback-pause-symbolic" if running else "media-playback-start-symbolic")
            button.set_tooltip_text(_("Pause") if running else _("Abspielen"))
            if running and state["pending"] is not None:
                # A click on the waveform before playing: jump there once the recording runs.
                target, state["pending"] = state["pending"], None
                GLib.timeout_add(150, lambda: (self.player.seek(target * (self.player.duration() or length)), refresh()) and False)
            if loaded and state["timer"] is None:
                state["timer"] = GLib.timeout_add(100, lambda: refresh() or state.update(timer=None))
            if not loaded:
                if state["timer"] is not None:
                    GLib.source_remove(state["timer"])
                    state["timer"] = None
                state["fraction"] = 0.0
                time_label.set_label(length_text())
                wave.queue_draw()

        def toggle(*_args):
            if self.player.on_state is show:
                self.player.toggle()
                return
            if not self.image_loader or not block.get("f"):
                return
            button.set_sensitive(False)

            def fetch():
                try:
                    path = self.image_loader(block["f"])
                except Exception as error:
                    print("LiNotes: Aufnahme nicht geladen:", error)
                    path = None
                GLib.idle_add(lambda: (button.set_sensitive(True), path and self.player.play(path, show)) and False)
            threading.Thread(target=fetch, daemon=True).start()

        def seek(gesture, _n, x, _y):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            fraction = max(0.0, min(1.0, x / max(1, wave.get_width())))
            if self.player.on_state is show:
                self.player.seek(fraction * (self.player.duration() or length))
                if self.player.paused:
                    self.player.toggle()
                refresh()
            else:
                state["pending"] = fraction
                toggle()

        button.connect("clicked", toggle)
        wave_click = Gtk.GestureClick()
        wave_click.connect("released", seek)
        wave.add_controller(wave_click)
        # The whole bubble: a click plays/pauses (button and waveform handle their own clicks).
        click = Gtk.GestureClick()
        click.connect("released", lambda gesture, *_args: (gesture.set_state(Gtk.EventSequenceState.CLAIMED), toggle()))
        bubble.add_controller(click)
        bubble.set_cursor_from_name("pointer")
        self.anchors[anchor] = {"attachment": dict(block), "picture": bubble, "player": (toggle, show)}
        self.add_child_at_anchor(bubble, anchor)
        if state["peaks"] is None and self.image_loader and block.get("f"):
            def measure():
                try:
                    peaks, seconds = audio.measure(self.image_loader(block["f"]))
                except Exception as error:
                    print("LiNotes: Wellenform nicht lesbar:", error)
                    return
                WAVEFORMS[block["f"]] = peaks
                if seconds and not block.get("d"):
                    LENGTHS[block["f"]] = seconds

                def done():
                    nonlocal length
                    state["peaks"] = peaks
                    if not length:
                        length = seconds
                        if self.player.on_state is not show:          # while it plays, the label counts down
                            time_label.set_label(length_text())
                    wave.queue_draw()
                GLib.idle_add(lambda: done() and False)
            threading.Thread(target=measure, daemon=True).start()

    def add_table(self, anchor, block):
        """A table (like Apple's): cells edited in place, saved with the note."""
        widget = NoteTable(model.table_rows(block), on_change=lambda: self.on_changed(self.buffer),
                           on_delete=lambda: self.delete_anchor_line(anchor))
        self.anchors[anchor] = {"table": widget, "picture": widget}
        self.fit_object(self.anchors[anchor])
        self.add_child_at_anchor(widget, anchor)
        return widget

    def insert_table(self, columns=3, rows=3):
        self.insert_image(None, table=model.new_table(columns, rows))

    def delete_anchor_line(self, anchor):
        """Remove the line holding a table (or other object) and save."""
        buffer = self.buffer
        for line in range(buffer.get_line_count()):
            start, _end, with_break = self.line_bounds(line)
            if start.get_child_anchor() is anchor:
                self.anchors.pop(anchor, None)
                buffer.delete(start, with_break)
                self.on_changed(buffer)
                return

    # ========================================================
    # FORMULAS (LaTeX, Profi-Funktion) – set by mathtex.py
    # ========================================================

    def math_size(self):
        """Formulas a little larger than the text (follows the text size setting)."""
        font = self.get_pango_context().get_font_description()
        size = font.get_size() / Pango.SCALE
        if not font.get_size_is_absolute():
            size *= 96 / 72
        return max(10.0, size * 1.15)

    def add_math(self, anchor, source):
        """A formula on a line of its own, centered; a click opens its source for editing."""
        area = Gtk.DrawingArea(css_classes=["math-block"])
        area.set_cursor_from_name("pointer")
        area.set_tooltip_text(_("Formel bearbeiten"))
        entry = {"math": source, "picture": area}
        self.anchors[anchor] = entry
        self.show_math(entry)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: self.edit_math(anchor))
        area.add_controller(click)
        self.add_child_at_anchor(area, anchor)
        return area

    def show_math(self, entry):
        """Set the formula once (drawing reuses the result, typing elsewhere costs nothing)."""
        area = entry["picture"]
        source = entry["math"]
        if source.strip():
            formula = mathtex.layout(source, self.math_size(), mathtex.measure)
        else:
            formula = mathtex.layout(_("\\text{Formel}"), self.math_size(), mathtex.measure)
        empty = not source.strip()
        pad = 6
        area.set_content_width(max(1, int(formula.width + 2 * pad + 1)))
        area.set_content_height(max(1, int(formula.height + 2 * pad + 1)))

        def draw(widget, cr, _width, _height):
            color = widget.get_color()
            if empty:
                cr.push_group()
            mathtex.draw(cr, formula, pad, pad, (color.red, color.green, color.blue))
            if empty:
                cr.pop_group_to_source()
                cr.paint_with_alpha(0.4)
        area.set_draw_func(draw)
        area.queue_draw()

    def refresh_math(self):
        for entry in self.anchors.values():
            if "math" in entry:
                self.show_math(entry)

    def math_entry(self, anchor):
        return self.anchors.get(anchor) if anchor in self.anchors and "math" in self.anchors[anchor] else None

    def set_math(self, anchor, source):
        entry = self.math_entry(anchor)
        if entry is None or entry["math"] == source:
            return
        entry["math"] = source
        self.show_math(entry)
        self.on_changed(self.buffer)

    def edit_math(self, anchor):
        """Source on the left side of a popover, the set formula live below it."""
        entry = self.math_entry(anchor)
        if entry is None:
            return
        popover = Gtk.Popover(position=Gtk.PositionType.BOTTOM)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("start", "end", "top", "bottom"):
            getattr(box, f"set_margin_{side}")(6)
        box.append(Gtk.Label(label=_("Formel (LaTeX)"), xalign=0, css_classes=["heading"]))
        source = Gtk.TextView(monospace=True, wrap_mode=Gtk.WrapMode.CHAR, top_margin=6, bottom_margin=6,
                              left_margin=6, right_margin=6, accepts_tab=False, css_classes=["card"])
        source.get_buffer().set_text(entry["math"])
        scroller = Gtk.ScrolledWindow(child=source, min_content_height=70, max_content_height=200, propagate_natural_height=True)
        scroller.set_size_request(440, -1)
        box.append(scroller)
        hint = Gtk.Label(label=_("z. B.  \\frac{a}{b}   x^2   \\sqrt{x}   \\alpha   \\sum_{i=1}^{n}"),
                         xalign=0, css_classes=["dim-label", "caption"])
        box.append(hint)
        problem = Gtk.Label(label=_("Rot markierte Teile kennt LiNotes nicht."), xalign=0, css_classes=["error", "caption"], visible=False)
        box.append(problem)
        buttons = Gtk.Box(spacing=8)
        remove = Gtk.Button(label=_("Löschen"), css_classes=["destructive-action"])
        buttons.append(remove)
        buttons.append(Gtk.Box(hexpand=True))
        done = Gtk.Button(label=_("Fertig"), css_classes=["suggested-action"])
        buttons.append(done)
        box.append(buttons)
        popover.set_child(box)

        def changed(buffer):
            text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
            self.set_math(anchor, text)
            problem.set_visible(bool(text.strip()) and mathtex.layout(text, 12, mathtex.measure).error)
        source.get_buffer().connect("changed", changed)
        done.connect("clicked", lambda _b: popover.popdown())
        remove.connect("clicked", lambda _b: (popover.popdown(), GLib.idle_add(lambda: self.delete_anchor_line(anchor) and False)))
        keys = Gtk.EventControllerKey()

        def key(_controller, keyval, _code, state):
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state & Gdk.ModifierType.CONTROL_MASK:
                popover.popdown()
                return True
            return False
        keys.connect("key-pressed", key)
        source.add_controller(keys)
        popover.set_parent(entry["picture"])
        popover.connect("closed", lambda p: GLib.idle_add(lambda: p.unparent() and False))
        popover.popup()
        source.grab_focus()

    def insert_math(self, source=""):
        """Format → Formel: a new formula line, its editor open right away."""
        self.insert_image(None, math=source)

    def insert_image(self, file_id, divider=False, attachment=None, table=None, math=None):
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        if not cursor.starts_line():
            cursor.forward_to_line_end()
            buffer.insert(cursor, "\n")
        elif buffer.get_text(*self.line_bounds(cursor.get_line())[:2], False):
            buffer.insert(cursor, "\n")
            cursor.backward_char()
        self.loading = True
        anchor = buffer.create_child_anchor(cursor)
        self.loading = False
        if divider:
            self.add_divider(anchor)
        elif table is not None:
            widget = self.add_table(anchor, table)
        elif math is not None:
            self.add_math(anchor, math)
        elif attachment:
            self.add_file(anchor, attachment)
        else:
            self.add_image(anchor, file_id)
        line = cursor.get_line()
        after = buffer.get_iter_at_line(line)[1]
        after.forward_to_line_end()
        buffer.insert(after, "\n")
        self.set_line_style(line, "body", 0, checked=False)
        start, _end, with_break = self.line_bounds(line)
        buffer.apply_tag_by_name("image", start, with_break)
        if math is not None:
            self.set_alignment("center", [line])
        if divider or attachment or table is not None or math is not None:
            # Typing goes on below the line.
            self.set_line_style(line + 1, "body", 0, checked=False)
            buffer.place_cursor(buffer.get_iter_at_line(line + 1)[1])
        self.on_changed(buffer)
        if table is not None:
            GLib.idle_add(lambda: widget.cells[0][0].grab_focus() and False)
        if math is not None:
            GLib.idle_add(lambda: self.edit_math(anchor) and False)


def file_details(block):
    """"PDF-Dokument · 1,2 MB" for the card."""
    size = int(block.get("b") or 0)
    if size >= 1024 * 1024:
        amount = f"{one_decimal(size / 1024 / 1024)} MB"
    elif size >= 1024:
        amount = f"{round(size / 1024)} KB"
    else:
        amount = _("{size} Bytes", size=size)
    if audio.is_audio(block) and block.get("d"):
        return f"{audio.duration_text(block['d'])} · {amount}"
    kind = Gio.content_type_get_description(Gio.content_type_from_mime_type(block.get("m") or "") or "application/octet-stream")
    return f"{kind} · {amount}"


def pdf_first_page(path):
    """A small PNG of the first page (pdftoppm from poppler-utils), cached next to the file."""
    import shutil
    import subprocess
    from pathlib import Path
    png = Path(str(path) + ".preview.png")
    if png.exists():
        return png
    if not shutil.which("pdftoppm"):
        return None
    subprocess.run(["pdftoppm", "-png", "-f", "1", "-l", "1", "-scale-to", "128", "-singlefile", str(path), str(png)[:-4]],
                   check=True, timeout=20, capture_output=True)
    return png if png.exists() else None


def accent_text(strong=False):
    """Text in the accent color (079d2369): #8A5D00 in light mode, the bright tones in dark mode.
    strong: results and @-mentions (dark: ACCENT), else links, note links, footnotes (dark: #B87D00)."""
    try:
        dark = Adw.StyleManager.get_default().get_dark()
    except Exception:
        dark = False
    if not dark:
        return rgba(*ACCENT_TEXT_LIGHT)
    return rgba(*(ACCENT if strong else ACCENT_TEXT_DARK))


def quiet_text():
    """Quotes and ticked-off lines: grey, but 4.5:1 or better in light and dark (card 44438bfb)."""
    try:
        dark = Adw.StyleManager.get_default().get_dark()
    except Exception:
        dark = False
    return rgba(0.66, 0.66, 0.69) if dark else rgba(0.42, 0.42, 0.45)


def rgba(red, green, blue, alpha=1.0):
    color = Gdk.RGBA()
    color.red, color.green, color.blue, color.alpha = red, green, blue, alpha
    return color

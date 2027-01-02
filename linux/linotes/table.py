"""A table inside a note (like Apple's tables): a grid of cells edited in place. Tab goes to the
next cell (a new row after the last one), right-click adds or removes rows and columns."""

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango
from .i18n import _

# A column is at least this wide (or as its longest word, up to WORD); an empty one has the width of 12 characters.
NARROW, WORD, EMPTY = 72, 170, 124
PADDING = 18


def column_widths(natural, least, available):
    """Column widths for [available] pixels: as wide as the text on one line if everything fits. Otherwise the columns
    share the room by how much text they hold, none below its [least] – then the table is wider and scrolls sideways."""
    if sum(natural) <= available:
        return list(natural)
    room = available - sum(least)
    if room <= 0:
        return list(least)
    wish = [n - l for n, l in zip(natural, least)]
    return [l + room * w // sum(wish) for l, w in zip(least, wish)]


class Cell(Gtk.TextView):
    """One cell: a single paragraph that wraps (card 36566e39 – an entry shows only the first characters)."""

    def __init__(self, text, on_change):
        super().__init__(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, css_classes=["table-cell"],
                         left_margin=8, right_margin=8, top_margin=6, bottom_margin=6)
        self.get_buffer().set_text(text)
        self.get_buffer().set_enable_undo(True)
        self.get_buffer().connect("insert-text", self.on_insert)
        self.get_buffer().connect("changed", lambda _buffer: on_change())

    def on_insert(self, buffer, location, text, _length):
        # A pasted line break would end the row in the plain-text form of the table ("x").
        if "\n" in text or "\r" in text:
            buffer.stop_emission_by_name("insert-text")
            buffer.insert(location, " ".join(text.split("\n")).replace("\r", ""))

    def get_text(self):
        buffer = self.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def at_edge(self, down):
        """The cursor is in the first / last visible line, so the arrow key leaves the cell."""
        place = self.get_buffer().get_iter_at_mark(self.get_buffer().get_insert())
        return not (self.forward_display_line(place) if down else self.backward_display_line(place))


class NoteTable(Gtk.ScrolledWindow):

    def __init__(self, rows, on_change, on_delete):
        super().__init__(vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                         propagate_natural_height=True, halign=Gtk.Align.START)
        self.grid = Gtk.Grid(css_classes=["note-table"], halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.set_child(self.grid)
        self.on_change = on_change
        self.on_delete = on_delete
        self.cells = []
        self.available = 600
        self.fit_source = None
        self.build(rows)

    # --- width ---

    def fit(self, available):
        """The editor has this much room for the table."""
        self.available = max(NARROW, available)
        self.fit_columns()

    def fit_soon(self):
        if self.fit_source is None:
            self.fit_source = GLib.timeout_add(150, self.fit_columns)

    def fit_columns(self):
        if self.fit_source is not None:
            GLib.source_remove(self.fit_source)
            self.fit_source = None
        natural, least = [], []
        for column in zip(*self.cells):
            wide, word = EMPTY, NARROW
            for cell in column:
                layout = cell.create_pango_layout(cell.get_text())
                if cell.has_css_class("table-first-row"):
                    bold = Pango.AttrList()
                    bold.insert(Pango.attr_weight_new(Pango.Weight.SEMIBOLD))
                    layout.set_attributes(bold)
                wide = max(wide, layout.get_pixel_size()[0] + PADDING)
                # The longest word: as narrow as the text gets when wrapped between words only.
                layout.set_width(0)
                layout.set_wrap(Pango.WrapMode.WORD)
                word = max(word, min(WORD, layout.get_pixel_size()[0] + PADDING))
            natural.append(wide)
            least.append(min(word, wide))
        widths = column_widths(natural, least, self.available - 2)
        for row in self.cells:
            for cell, width in zip(row, widths):
                cell.set_size_request(width, -1)
        needed = sum(widths) + 2
        self.set_size_request(min(needed, self.available), -1)
        # Room for the scroll bar below the last row.
        self.grid.set_margin_bottom(12 if needed > self.available else 0)
        return False

    # --- content ---

    def rows(self):
        return [[cell.get_text() for cell in row] for row in self.cells]

    def build(self, rows, focus=None):
        while (child := self.grid.get_first_child()) is not None:
            self.grid.remove(child)
        self.cells = []
        for r, row in enumerate(rows):
            line = []
            for c, text in enumerate(row):
                cell = Cell(text, self.on_edit)
                if r == 0:
                    cell.add_css_class("table-first-row")
                keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
                keys.connect("key-pressed", self.on_key, r, c)
                cell.add_controller(keys)
                menu = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
                menu.connect("pressed", self.on_menu, cell, r, c)
                cell.add_controller(menu)
                self.grid.attach(cell, c, r, 1, 1)
                line.append(cell)
            self.cells.append(line)
        self.fit_columns()
        if focus is not None:
            r, c = focus
            r = min(max(r, 0), len(self.cells) - 1)
            c = min(max(c, 0), len(self.cells[0]) - 1)
            self.cells[r][c].grab_focus()

    def on_edit(self):
        self.fit_soon()
        self.on_change()

    def change(self, rows, focus=None):
        self.build(rows, focus)
        self.on_change()

    # --- keys: Tab / Shift+Tab / Enter move between cells ---

    def on_key(self, _controller, keyval, _keycode, state, r, c):
        rows, columns = len(self.cells), len(self.cells[0])
        if keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            back = keyval == Gdk.KEY_ISO_Left_Tab or state & Gdk.ModifierType.SHIFT_MASK
            index = r * columns + c + (-1 if back else 1)
            if index >= rows * columns:
                # Like Apple: Tab in the last cell adds a row.
                self.change(self.rows() + [[""] * columns], (rows, 0))
            elif index >= 0:
                self.cells[index // columns][index % columns].grab_focus()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if r + 1 < rows:
                self.cells[r + 1][c].grab_focus()
            return True
        plain = not state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Up and plain and r > 0 and self.cells[r][c].at_edge(False):
            self.cells[r - 1][c].grab_focus()
            return True
        if keyval == Gdk.KEY_Down and plain and r + 1 < rows and self.cells[r][c].at_edge(True):
            self.cells[r + 1][c].grab_focus()
            return True
        return False

    # --- right-click: rows and columns ---

    def on_menu(self, gesture, _n, x, y, cell, r, c):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        popover = Gtk.Popover(has_arrow=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        rows, columns = len(self.cells), len(self.cells[0])

        def item(label, action, enabled=True, destructive=False):
            button = Gtk.Button(label=label, css_classes=["flat"] + (["error"] if destructive else []), sensitive=enabled)
            button.get_child().set_xalign(0)
            button.connect("clicked", lambda _button: (popover.popdown(), GLib.idle_add(lambda: action() and False)))
            box.append(button)

        item(_("Zeile darüber einfügen"), lambda: self.add_row(r))
        item(_("Zeile darunter einfügen"), lambda: self.add_row(r + 1))
        item(_("Spalte links einfügen"), lambda: self.add_column(c))
        item(_("Spalte rechts einfügen"), lambda: self.add_column(c + 1))
        box.append(Gtk.Separator())
        item(_("Zeile löschen"), lambda: self.remove_row(r), rows > 1)
        item(_("Spalte löschen"), lambda: self.remove_column(c), columns > 1)
        item(_("Tabelle löschen"), self.on_delete, destructive=True)
        popover.set_child(box)
        popover.set_parent(cell)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rect)
        popover.connect("closed", lambda p: p.unparent())
        popover.popup()

    def add_row(self, at):
        rows = self.rows()
        rows.insert(at, [""] * len(rows[0]))
        self.change(rows, (at, 0))

    def add_column(self, at):
        self.change([row[:at] + [""] + row[at:] for row in self.rows()], (0, at))

    def remove_row(self, at):
        rows = self.rows()
        del rows[at]
        self.change(rows, (at, 0))

    def remove_column(self, at):
        self.change([row[:at] + row[at + 1:] for row in self.rows()], (0, at))

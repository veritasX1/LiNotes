"""Note boxes (card b51e91a0): paragraphs in a tinted box with a sign – info, tip, warning, question. A box is a run of paragraphs
of one kind; the same names, rules and colors as on Android (ui/Hints.kt), see shared/hinweise/faelle.json."""

import math

from .i18n import _

KINDS = ("info", "tip", "warn", "ask")
LABELS = {"info": _("Info"), "tip": _("Tipp"), "warn": _("Warnung"), "ask": _("Frage")}
# Apple's accessible blue, green, orange and purple (light, dark): the sign stands out 3:1 or better on every ground.
COLORS = {"info": ("#0040DD", "#409CFF"), "tip": ("#248A3D", "#30DB5B"), "warn": ("#C93400", "#FFB340"), "ask": ("#8944AB", "#DA8FFF")}


def color(kind, dark=False):
    text = COLORS[kind][bool(dark)]
    return tuple(int(text[at:at + 2], 16) / 255 for at in (1, 3, 5))


def ground(kind, dark=False):
    """The ground of the box: light enough for black text, dark enough for white."""
    return (*color(kind, dark), 0.20 if dark else 0.12)


def begins(kinds, index):
    """The first paragraph of a box?"""
    return kinds[index] in KINDS and (index == 0 or kinds[index - 1] != kinds[index])


def end(kinds, index):
    """The last paragraph of the box [index] is in."""
    while index + 1 < len(kinds) and kinds[index + 1] == kinds[index]:
        index += 1
    return index


def box(cr, x, y, width, height, top, bottom, radius=10):
    """The outline of a box or of a piece of it: rounded only where it begins and ends."""
    up, down = min(radius, height / 2) if top else 0, min(radius, height / 2) if bottom else 0
    cr.new_sub_path()
    cr.arc(x + width - up, y + up, up, -math.pi / 2, 0)
    cr.arc(x + width - down, y + height - down, down, 0, math.pi / 2)
    cr.arc(x + down, y + height - down, down, math.pi / 2, math.pi)
    cr.arc(x + up, y + up, up, math.pi, 1.5 * math.pi)
    cr.close_path()


def draw(cr, kind, x, y, r, dark=False):
    """The sign in a circle (warning: a triangle) of radius [r] around x, y."""
    import cairo
    cr.save()
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_source_rgb(*color(kind, dark))
    cr.new_path()
    if kind == "warn":
        cr.move_to(x, y - r)
        cr.line_to(x + r * 1.08, y + r * 0.88)
        cr.line_to(x - r * 1.08, y + r * 0.88)
        cr.close_path()
        cr.set_line_width(r * 0.25)
        cr.fill_preserve()
        cr.stroke()
    else:
        cr.arc(x, y, r, 0, 2 * math.pi)
        cr.fill()
    cr.set_source_rgb(*((0, 0, 0) if dark else (1, 1, 1)))

    def dot(at, size):
        cr.arc(x, y + at * r, size * r, 0, 2 * math.pi)
        cr.fill()

    def line(x1, y1, x2, y2, width=0.2):
        cr.set_line_width(width * r)
        cr.move_to(x + x1 * r, y + y1 * r)
        cr.line_to(x + x2 * r, y + y2 * r)
        cr.stroke()
    if kind == "info":
        dot(-0.45, 0.13)
        line(0, -0.08, 0, 0.5)
    elif kind == "warn":
        line(0, -0.35, 0, 0.2)
        dot(0.55, 0.12)
    elif kind == "tip":          # a light bulb
        dot(-0.17, 0.4)
        line(-0.15, 0.38, 0.15, 0.38, 0.13)
        line(-0.15, 0.58, 0.15, 0.58, 0.13)
    else:                        # a question mark
        cr.set_line_width(0.2 * r)
        cr.arc(x, y - 0.25 * r, 0.27 * r, math.pi, 2.35 * math.pi)
        cr.line_to(x, y + 0.2 * r)
        cr.stroke()
        dot(0.55, 0.12)
    cr.restore()

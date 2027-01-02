"""Helpers around the synced objects: notes, folders, lists, boards."""

import datetime
import re
import time
from . import dates
from .i18n import _, ngettext


# --- notes ------------------------------------------------------

# Levels with "/" (3644f8a0): #projekt/linotes. Not the anchor of a web address (…/#anker). Same as Model.tagPattern on Android.
TAG = re.compile(r"(?<![\w#/])#([^\W\d_][\w-]{0,40}(?:/[\w-]{1,40})*)", re.UNICODE)

BLOCK_TYPES = (
    "title", "heading", "subheading", "body", "mono", "quote",
    "bullet", "dash", "number", "check", "image",
)


def note_blocks(note):
    return note["data"].get("body") or []


def blocks_title(blocks):
    for block in blocks:
        text = block.get("x", "").strip()
        if text:
            return text[:120]
    return ""


def note_title(note, locked_label=_("Gesperrte Notiz")):
    """Locked notes keep their title visible, like in Apple's Notes (only the
    content is behind the notes password)."""
    data = note["data"]
    if data.get("enc"):
        return data.get("title") or locked_label
    return blocks_title(note_blocks(note)) or data.get("title") or _("Neue Notiz")


def note_preview(note):
    """The text after the title, like the second line in Apple's Notes list."""
    if note["data"].get("enc"):
        return ""
    lines = [block.get("x", "").strip() for block in note_blocks(note)]
    lines = [line for line in lines if line]
    return " ".join(lines[1:])[:160]


def note_image(note):
    if note["data"].get("enc"):
        return None
    for block in note_blocks(note):
        if block.get("t") == "image" and block.get("f"):
            return block["f"]
    return None


def note_tags(note):
    if note["data"].get("enc"):
        return set()
    tags = set()
    for block in note_blocks(note):
        tags.update(tag.lower() for tag in TAG.findall(block.get("x", "")))
    return tags


def tag_within(tag, wanted):
    """Is it the tag [wanted] or one below it? #projekt has #projekt/linotes in it, but not #projekte."""
    return tag == wanted or tag.startswith(wanted + "/")


def tag_levels(tags):
    """The tags with every level above them: #a/b/c alone gives a, a/b and a/b/c."""
    return {tag[:end] for tag in tags for end in [i for i, sign in enumerate(tag) if sign == "/"] + [len(tag)]}


NOTE_LINK = "n:"
MENTION = "m:"
# A link to a heading (694eaa2d): on the same stretch as the note link lies a second span with the text of the heading. Earlier versions do
# not know it and open the note at its top. The same in Android's Model.kt.
HEADING_LINK = "nh:"


def link_target(span_name):
    """The note id of a note link span ("n:<id>"), otherwise None."""
    return span_name[len(NOTE_LINK):] if isinstance(span_name, str) and span_name.startswith(NOTE_LINK) else None


def heading_target(span_name):
    """The text of the heading a span "nh:<text>" leads to, otherwise None."""
    return span_name[len(HEADING_LINK):] or None if isinstance(span_name, str) and span_name.startswith(HEADING_LINK) else None


def heading_of(spans, start, end):
    """The heading the note link from [start] to [end] leads to; None: to the note itself."""
    return next((heading_target(span[2]) for span in spans if len(span) == 3 and span[0] == start and span[1] == end and heading_target(span[2])), None)


def link_text(title, heading=None):
    return f"{title} › {heading}" if heading else title


def day_note(notes, day, user_id):
    """The note for [day] (34ea608b), known by its field "day", so it stays the one for the day whatever its title becomes. Only my own
    counts, somebody else's in a shared folder does not. The same in Android's Model.dayNote."""
    return min((note for note in notes if note["data"].get("day") == day.isoformat() and not note["data"].get("trashed") and note["owner"] == user_id),
               key=lambda note: note["data"].get("created") or 0, default=None)


def day_id(day, user_id):
    """The same id on all my devices: two that start the day without a connection end up with one note."""
    return f"day-{user_id}-{day.isoformat()}"


def linked_from(notes, note_id):
    """The notes that link to this one with „>>“, newest first (a4cbb82d; the same in Android's Model.linkedFrom).
    Locked notes and those in the trash say nothing."""
    return sorted((note for note in notes if note["id"] != note_id and not note["data"].get("trashed") and not note["data"].get("enc")
                   and any(link_target(span[2]) == note_id for block in note_blocks(note) for span in block.get("s") or [] if len(span) > 2)),
                  key=modified, reverse=True)


# --- templates (Vorlagen) ---------------------------------------------------

WEEKDAY_NAMES = [_("Montag"), _("Dienstag"), _("Mittwoch"), _("Donnerstag"), _("Freitag"), _("Samstag"), _("Sonntag")]
PLACEHOLDER = re.compile(r"\{\{(Datum|Uhrzeit|Wochentag)\}\}")


def _t(kind, text=""):
    return {"t": kind, "x": text}


# Shipped templates (the same in Android's Model.BUILTIN_TEMPLATES): key, name, blocks.
BUILTIN_TEMPLATES = [
    ("besprechung", _("Besprechung"), [
        _t("title", _("Besprechung {{Datum}}")), _t("body", _("{{Wochentag}}, {{Datum}}, {{Uhrzeit}} Uhr")),
        _t("heading", _("Teilnehmer")), _t("bullet"), _t("heading", _("Themen")), _t("number"),
        _t("heading", _("Beschlüsse")), _t("body"), _t("heading", "Aufgaben"), _t("check")]),
    ("protokoll", _("Protokoll"), [
        _t("title", _("Protokoll {{Datum}}")), _t("body", _("Ort: ")), _t("body", _("Anwesend: ")),
        _t("heading", _("Verlauf")), _t("body"), _t("heading", _("Ergebnisse")), _t("bullet")]),
    ("reise", _("Reisecheckliste"), [
        _t("title", _("Packliste")), _t("heading", _("Dokumente")), _t("check", _("Ausweis oder Reisepass")), _t("check", _("Tickets")),
        _t("check", _("Versicherungskarte")), _t("heading", _("Kleidung")), _t("check"), _t("heading", _("Technik")),
        _t("check", _("Ladegerät")), _t("check", _("Kopfhörer")), _t("heading", _("Vor der Abreise")), _t("check", _("Pflanzen gießen")),
        _t("check", _("Fenster schließen"))]),
    ("tagebuch", _("Tagebuch"), [_t("title", _("{{Wochentag}}, {{Datum}}")), _t("body")]),
]


def fill_template(blocks, now):
    """A copy of the blocks with {{Datum}}, {{Uhrzeit}}, {{Wochentag}} filled in; formatting spans
    move with the text (Android: Model.fillTemplate)."""
    values = {"Datum": dates.full(now), "Uhrzeit": now.strftime("%H:%M"), "Wochentag": WEEKDAY_NAMES[now.weekday()]}
    result = []
    for block in blocks:
        block = {**block}
        text = block.get("x", "")
        spans = [list(span) for span in block.get("s") or []]
        shift_at = []
        out, last = [], 0
        for match in PLACEHOLDER.finditer(text):
            out.append(text[last:match.start()])
            value = values[match.group(1)]
            out.append(value)
            shift_at.append((match.start(), match.end(), len(value) - (match.end() - match.start())))
            last = match.end()
        if shift_at:
            out.append(text[last:])
            block["x"] = "".join(out)
            for span in spans:
                for position in (0, 1):
                    delta = sum(change for start, end, change in shift_at if span[position] >= end)
                    span[position] += delta
            if spans:
                block["s"] = spans
        result.append(block)
    return result


FOOTNOTE = "fn:"


def footnote_text(span_name):
    """The text of a footnote span ("fn:<text>") – a Profi-Funktion – otherwise None."""
    return span_name[len(FOOTNOTE):] if isinstance(span_name, str) and span_name.startswith(FOOTNOTE) else None


def footnotes(blocks):
    """The footnote texts of a note in reading order (numbered 1, 2, … in the text) – for the list
    under the note and the PDF (Android: Model.footnotes)."""
    result = []
    for block in blocks:
        for span in sorted(block.get("s") or [], key=lambda span: span[0] if span else 0):
            text = footnote_text(span[2]) if len(span) == 3 else None
            if text is not None:
                result.append(text)
    return result


def mention_target(span_name):
    """The user id of an @-mention span ("m:<id>"), otherwise None."""
    if isinstance(span_name, str) and span_name.startswith(MENTION) and span_name[len(MENTION):].isdigit():
        return int(span_name[len(MENTION):])
    return None


def mentions_of(blocks, user_id):
    """How often a user is @-mentioned in the blocks (for notifications)."""
    return sum(1 for block in blocks for span in block.get("s") or []
               if len(span) == 3 and mention_target(span[2]) == user_id)


def refresh_note_links(block, title_of, name_of=None):
    """Note links show the current title of the linked note (like Apple's Notes), mentions
    the current name ("@Name"). title_of(id)/name_of(uid) return it or None (gone – the old
    text stays). Returns the block itself when nothing changed, otherwise an updated copy."""
    spans = block.get("s") or []
    links = []
    for span in spans:
        try:
            start, end, name = span
        except ValueError:
            continue
        target = link_target(name)
        person = mention_target(name)
        title = title_of(target) if target else None
        if title:
            title = link_text(title, heading_of(spans, start, end))
        if person is not None and name_of:
            title = name_of(person)
            title = "@" + title if title and title != "?" else None
        text = block.get("x", "")
        if title and title != text[int(start):int(end)]:
            links.append((int(start), int(end), title))
    if not links:
        return block
    text = block.get("x", "")
    new_spans = [list(span) for span in spans if len(span) == 3]
    # Back to front, so the offsets of earlier links stay valid.
    for start, end, title in sorted(links, reverse=True):
        text = text[:start] + title + text[end:]
        delta = len(title) - (end - start)
        for span in new_spans:
            if span[0] >= end:
                span[0] += delta
            elif span[0] > start:
                span[0] = start
            if span[1] >= end:
                span[1] += delta
            elif span[1] > start:
                span[1] = start + len(title)
    updated = dict(block)
    updated["x"] = text
    updated["s"] = sorted(span for span in new_spans if span[0] < span[1])
    return updated


# Other names a note is found by (40fa387d): "aliases", a list of texts. The same in Android's Model.aliases.
ALIASES_MAX, ALIAS_LENGTH = 10, 80


def clean_aliases(names):
    clean = {}
    for name in names:
        name = re.sub(r"\s+", " ", name).strip()[:ALIAS_LENGTH].strip()
        if name:
            clean.setdefault(name.lower(), name)
    return list(clean.values())[:ALIASES_MAX]


def aliases(note):
    names = note["data"].get("aliases")
    return clean_aliases(name for name in names if isinstance(name, str)) if isinstance(names, list) else []


def with_aliases(data, typed):
    """The data with the names as typed, with commas between them; none: the note has no such field."""
    names = clean_aliases(re.split(r"[,\n]", typed))
    rest = {key: value for key, value in data.items() if key != "aliases"}
    return {**rest, "aliases": names} if names else rest


def note_matches(note, query):
    """Is the note found by [query] (in small letters): in its text, its title or its other names?"""
    return any(query in text.lower() for text in (note_text(note), note_title(note), *aliases(note)))


def link_choices(notes, exclude=None, query="", limit=8):
    """Notes offered after typing ">>": newest first, filtered by the typed text."""
    query = query.strip().lower()
    found = [n for n in notes if n["id"] != exclude and not n["data"].get("trashed")
             and (not query or query in note_title(n).lower() or any(query in name.lower() for name in aliases(n)))]
    found.sort(key=lambda n: -modified(n))
    return found[:limit]


def heading_choices(notes, query, limit=8):
    """[(note, heading)] offered after typing ">>": from two letters on those that contain them; "Reise#Pack" looks for "Pack" in the notes
    called "Reise". What is locked is not offered."""
    within, sharp, part = query.partition("#") if "#" in query else ("", "", query)
    within, part, found = within.strip().lower(), part.strip().lower(), []
    if not sharp and len(part) < 2:
        return []
    for note in sorted(notes, key=modified, reverse=True):
        if note["data"].get("trashed") or note["data"].get("enc") or within and not any(within in name.lower() for name in (note_title(note), *aliases(note))):
            continue
        texts = [str(block.get("x") or "").strip() for block in note_blocks(note) if block.get("t") in ("heading", "subheading")]
        found += [(note, text) for text in dict.fromkeys(texts) if text and part in text.lower()]
        if len(found) >= limit:
            break
    return found[:limit]


def block_lines(blocks):
    """One comparable string per block (text, or the kind and file for images and files)."""
    return [f"{b.get('t')}:{b.get('x', '')}{b.get('f', '')}" for b in blocks]


def changed_lines(old, new):
    """Indices in `new` of lines that are new or changed compared to `old` (longest common
    subsequence, like a diff). Mirrors Model.changedLines on Android."""
    n, m = len(old), len(new)
    length = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            length[i][j] = length[i + 1][j + 1] + 1 if old[i] == new[j] else max(length[i + 1][j], length[i][j + 1])
    kept, i, j = set(), 0, 0
    while i < n and j < m:
        if old[i] == new[j]:
            kept.add(j)
            i, j = i + 1, j + 1
        elif length[i + 1][j] >= length[i][j + 1]:
            i += 1
        else:
            j += 1
    return sorted(set(range(m)) - kept)


def note_text(note):
    return "\n".join(block.get("x", "") for block in note_blocks(note))


def modified(obj):
    return obj["data"].get("modified") or obj.get("updated") or 0


def created(obj):
    return obj["data"].get("created") or modified(obj)


NOTE_SORTS = (("modified", _("Bearbeitungsdatum")), ("created", _("Erstellungsdatum")), ("title", _("Titel")))


def sort_notes(notes, order="modified"):
    """Like Apple: pinned notes first, then by edit date, creation date (both
    newest first, grouped by day) or title (A–Z, no date groups).
    Returns [(note, group, timestamp shown in the row)]."""
    stamp = created if order == "created" else modified
    pinned = [note for note in notes if note["data"].get("pinned") and not note["data"].get("trashed")]
    others = [note for note in notes if note not in pinned]
    for part in (pinned, others):
        if order == "title":
            part.sort(key=lambda note: note_title(note).casefold())
        else:
            part.sort(key=stamp, reverse=True)
    return [(note, _("Angeheftet"), stamp(note)) for note in pinned] + \
        [(note, (_("Notizen") if pinned else "") if order == "title" else date_group(stamp(note)), stamp(note))
         for note in others]


def date_group(timestamp, today=None):
    """Heute / Gestern / Vorherige 7 Tage / Vorherige 30 Tage / Monat Jahr."""
    today = today or datetime.date.today()
    day = datetime.date.fromtimestamp(timestamp)
    delta = (today - day).days
    if delta <= 0:
        return _("Heute")
    if delta == 1:
        return _("Gestern")
    if delta < 7:
        return _("Vorherige 7 Tage")
    if delta < 30:
        return _("Vorherige 30 Tage")
    if day.year == today.year:
        return MONTHS[day.month - 1]
    return f"{MONTHS[day.month - 1]} {day.year}"


MONTHS = [
    _("Januar"), _("Februar"), _("März"), _("April"), _("Mai"), _("Juni"),
    _("Juli"), _("August"), _("September"), _("Oktober"), _("November"), _("Dezember"),
]

WEEKDAYS = [_("Montag"), _("Dienstag"), _("Mittwoch"), _("Donnerstag"), _("Freitag"), _("Samstag"), _("Sonntag")]


def short_date(timestamp):
    """Like Apple's list: time today, weekday this week, date otherwise."""
    moment = datetime.datetime.fromtimestamp(timestamp)
    today = datetime.date.today()
    delta = (today - moment.date()).days
    if delta <= 0:
        return moment.strftime("%H:%M")
    if delta == 1:
        return _("Gestern")
    if delta < 7:
        return WEEKDAYS[moment.weekday()]
    return dates.compact(moment)


def long_date(timestamp):
    moment = datetime.datetime.fromtimestamp(timestamp)
    return _("{day}. {value} {year} um {moment:%H:%M}", day=moment.day, value=MONTHS[moment.month - 1], year=moment.year, moment=moment)


def now():
    return time.time()


def empty_note_body():
    return [{"t": "title", "x": ""}]


# --- tables (like Apple's tables in Notes) ----------------------------
# Block {"t": "table", "r": [["A", "B"], ["C", "D"]], "x": "A | B\nC | D"}: "r" are the rows of
# cell texts, "x" the same as plain text so search, previews and older versions still have it.

def table_rows(block):
    """The cells as a rectangle of strings (missing cells filled in, at least 1×1)."""
    rows = [[str(cell) for cell in row] for row in (block.get("r") or []) if isinstance(row, list)]
    width = max((len(row) for row in rows), default=0) or 1
    rows = [row + [""] * (width - len(row)) for row in rows] or [[""]]
    return rows


def table_text(rows):
    return "\n".join(" | ".join(row) for row in rows)


def table_block(rows):
    rows = table_rows({"r": rows})
    return {"t": "table", "r": rows, "x": table_text(rows)}


def new_table(columns=3, rows=3):
    return table_block([[""] * columns for _ in range(rows)])


def is_empty_body(blocks):
    """Nothing typed, no picture, file or divider (whitespace does not count)."""
    return all(b.get("t", "body") not in ("image", "file", "divider", "table") and not b.get("x", "").strip() for b in blocks)


# --- folders ----------------------------------------------------

def folder_parent(sync, folder):
    """Parent folder id, or None at the top (also when the parent is gone)."""
    parent = folder["data"].get("parent")
    return parent if parent and parent != folder["id"] and sync.get(parent) else None


def folder_sort_key(folder):
    return (folder["data"].get("order", 0), folder["data"].get("name", "").lower())


def folder_tree(sync, folders):
    """[(folder, depth)] depth-first. A folder whose parent is not among
    `folders` starts a tree of its own (e.g. a shared folder in a private one)."""
    ids = {folder["id"] for folder in folders}
    children = {}
    for folder in folders:
        parent = folder_parent(sync, folder)
        children.setdefault(parent if parent in ids else None, []).append(folder)
    result, seen = [], set()

    def walk(parent, depth):
        for folder in sorted(children.get(parent, []), key=folder_sort_key):
            if folder["id"] in seen:
                continue
            seen.add(folder["id"])
            result.append((folder, depth))
            walk(folder["id"], depth + 1)
    walk(None, 0)
    return result


def folder_descendants(sync, folder_id):
    """Ids of all folders below `folder_id` (not including it)."""
    found, todo = set(), [folder_id]
    folders = sync.objects("folder")
    while todo:
        current = todo.pop()
        for folder in folders:
            if folder["data"].get("parent") == current and folder["id"] not in found and folder["id"] != folder_id:
                found.add(folder["id"])
                todo.append(folder["id"])
    return found


def folder_label(sync, folder):
    """A folder to choose: its path, and whether others see it."""
    path = folder_path(sync, folder)
    return _("{name} (geteilt)", name=path) if folder.get("share") else path


def folder_path(sync, folder):
    """"Projekte › LiNotes › Entwicklung" – for move dialogs."""
    names, current, guard = [], folder, 0
    while current is not None and guard < 32:
        names.append(current["data"].get("name") or ngettext("Ordner", "Ordner", 1))
        parent = folder_parent(sync, current)
        current = sync.get(parent) if parent else None
        guard += 1
    return " › ".join(reversed(names))


# --- board cards ------------------------------------------------

# Like Apple's Reminders: none, low, medium, high – shown as ! / !! / !!! before the title.
PRIORITIES = [(None, _("Keine")), ("niedrig", _("Niedrig")), ("mittel", _("Mittel")), ("hoch", _("Hoch"))]
PRIORITY_MARKS = {"niedrig": "!", "mittel": "!!", "hoch": "!!!"}


# How a board shows its cards (2df5d14f): its field "sort", missing means their own order. That order ("order") is never touched. Same as
# Android's Model.CARD_SORTS.
CARD_SORTS = [("", _("Eigene Reihenfolge")), ("priority", _("Nach Priorität sortieren")), ("due", _("Nach Fälligkeit sortieren"))]


def sort_cards(cards, sort):
    own = sorted(cards, key=lambda card: card["data"].get("order") or 0)
    if sort == "priority":
        ranks = {"hoch": 0, "mittel": 1, "niedrig": 2}
        return sorted(own, key=lambda card: ranks.get(card["data"].get("priority"), 3))
    if sort == "due":
        def due(card):
            text = str(card["data"].get("due") or "")
            try:
                return datetime.date.fromisoformat(text).isoformat() if len(text) == 10 else "9999-99-99"
            except ValueError:
                return "9999-99-99"
        return sorted(own, key=due)
    return own


def board_columns(sync, board_id):
    return sorted((c for c in sync.objects("column") if c["data"].get("board") == board_id),
                  key=lambda c: c["data"].get("order", 0))


def done_fields(sync, board_id, column_id):
    """A card counts as done while it is in the last column; remember since when."""
    columns = board_columns(sync, board_id)
    if columns and columns[-1]["id"] == column_id:
        return {"done_at": time.time()}
    return {"done_at": None}


def history_entry(sync, column_id):
    """One step of a card's status history. The column name is kept as it was,
    so the history stays readable after a column is renamed or deleted."""
    column = sync.get(column_id)
    return {"c": column_id, "n": column["data"].get("name", "") if column else "",
            "at": time.time(), "by": sync.user_id}


def new_card_fields(sync, column_id):
    """Fields every new card gets: who created it when, and the first history step."""
    return {"created_by": sync.user_id, "created": time.time(), "history": [history_entry(sync, column_id)]}


def move_fields(sync, card, column_id):
    """Fields for moving a card to another column: done date and history.
    The history is written on every board; only development projects show it."""
    data = card["data"]
    if column_id == data.get("column"):
        return {"column": column_id}
    return {"column": column_id, **done_fields(sync, data.get("board"), column_id),
            "history": list(data.get("history") or []) + [history_entry(sync, column_id)]}


def is_dev_board(sync, board_id):
    board = sync.get(board_id)
    return bool(board and board["data"].get("dev"))



# Card comments ("[Name dd.mm. HH:MM] text", as linotes-cli and the team write them): each person's head in the
# colour the board gives them (way C). Only shown – the notes stay plain text. Keys as the text
# colours of notes, plus a dark yellow that still reads on white (the team has one); without any the board looks
# as before.
COMMENT_COLORS = {"purple": "#9B51E0", "pink": "#E0457F", "orange": "#E07A00", "mint": "#12A594", "blue": "#1C8CE0",
                  "yellow": "#B88A00"}
COMMENT_HEAD = re.compile(r"\[([^\[\]\n]+?) \d{2}\.\d{2}\. \d{2}:\d{2}\]")


def comment_heads(text, line_start=True):
    """(start, end, name) of the comment heads in [text] – at a line's start only, unless the lines were joined
    (the card's preview)."""
    return [(m.start(), m.end(), m.group(1)) for m in COMMENT_HEAD.finditer(text or "")
            if not line_start or m.start() == 0 or text[m.start() - 1] == "\n"]


def comment_colors(sync, board_id):
    """{name: "#rrggbb"} the board gives the people who comment; empty = nothing coloured."""
    board = sync.get(board_id)
    chosen = (board["data"].get("colors") if board else None) or {}
    return {name: COMMENT_COLORS[key] for name, key in chosen.items() if key in COMMENT_COLORS}


def comment_names(sync, board_id):
    """Who can get a colour: the board's people and everyone who commented on one of its cards."""
    board = sync.get(board_id)
    names = {sync.user_name(uid) for uid in set(sync.share_members(board.get("share"))) | {sync.user_id}} if board else set()
    for card in sync.objects("card"):
        if card["data"].get("board") == board_id:
            names.update(name for _s, _e, name in comment_heads(card["data"].get("notes")))
    names.discard("?")
    return sorted(names, key=str.lower)

def clip_text(text, limit):
    """At most `limit` characters, cut at a word end with "…" – a cheap stand-in for GTK's line limit
    with ellipsis, which made a board with many cards four times slower to lay out."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    space = cut.rfind(" ")
    if space > limit * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,.;:–-") + "…"


def archived(obj):
    """In the archive (notes, lists, boards, plans) – a mark on the object, so for everyone it is shared with."""
    return bool(obj and obj["data"].get("archived"))


def set_archived(sync, object_id, on):
    obj = sync.get(object_id)
    if obj is None:
        return
    data = dict(obj["data"])
    if on:
        data["archived"] = time.time()
    else:
        data.pop("archived", None)
    sync.put(obj["kind"], data, obj.get("share"), object_id)


def short_id(object_id):
    return object_id[:8]


def card_search_text(card, user_name=None):
    """Everything a card can be found by: id, title, notes, impact, verification, version,
    commits, file and evidence names, the person in charge. Lower case (casefold)."""
    data = card["data"]
    parts = [card["id"], data.get("title"), data.get("notes"), data.get("impact"), data.get("verification"),
             data.get("version")]
    parts += [f"{c.get('h', '')} {c.get('m', '')}" for c in data.get("commits") or []]
    parts += [item.get("n", "") for item in (data.get("files") or []) + (data.get("evidence") or [])]
    if user_name is not None and data.get("assignee") is not None:
        parts.append(user_name(data["assignee"]))
    return " ".join(str(part) for part in parts if part).casefold()


def card_matches(card, query, user_name=None):
    """Every word of the query is somewhere in the card (the same in Android's Model.cardMatches)."""
    words = query.casefold().split()
    if not words:
        return True
    text = card_search_text(card, user_name)
    return all(word in text for word in words)


def moment_label(timestamp):
    moment = datetime.datetime.fromtimestamp(timestamp)
    delta = (datetime.date.today() - moment.date()).days
    if delta == 0:
        return _("heute, {time}", time=f"{moment:%H:%M}")
    if delta == 1:
        return _("gestern, {time}", time=f"{moment:%H:%M}")
    return dates.full(moment)


def card_dates(card, dev=False):
    """Erstellt … · Bearbeitet … · Erledigt … (whatever is known).
    Ordinary boards keep it short: created and done only."""
    data = card["data"]
    parts = []
    if data.get("created"):
        parts.append(_("Erstellt ") + moment_label(data["created"]))
    if dev and card.get("updated") and (not data.get("created") or card["updated"] - data["created"] > 60):
        parts.append(_("Bearbeitet ") + moment_label(card["updated"]))
    if data.get("done_at"):
        parts.append(_("Erledigt ") + moment_label(data["done_at"]))
    return " · ".join(parts)


# --- default containers -----------------------------------------

def default_private_folder(user_id):
    return f"notes-{user_id}"


def default_list(user_id):
    return f"list-{user_id}"


def default_board(user_id):
    return f"board-{user_id}"


DEFAULT_COLUMNS = [("offen", _("Offen")), ("arbeit", _("In Arbeit")), ("fertig", _("Erledigt"))]


def ensure_defaults(sync):
    """Create the standard folder, list and board once (stable ids).
    Everything starts private; sharing is a deliberate step."""
    user_id = sync.user_id
    if sync.get(default_private_folder(user_id)) is None and default_private_folder(user_id) not in sync.state["remote"]:
        sync.put("folder", {"name": _("Notizen"), "order": 0}, None, default_private_folder(user_id), notify=False)
    if sync.get(default_list(user_id)) is None and default_list(user_id) not in sync.state["remote"]:
        sync.put("list", {"name": _("Einkaufsliste"), "color": "gelb", "grocery": True, "order": 0},
                 None, default_list(user_id), notify=False)
    board = default_board(user_id)
    if sync.get(board) is None and board not in sync.state["remote"]:
        sync.put("board", {"name": _("Aufgaben"), "order": 0}, None, board, notify=False)
        for order, (key, name) in enumerate(DEFAULT_COLUMNS):
            sync.put("column", {"board": board, "name": name, "order": order}, None, f"{board}-{key}", notify=False)


# --- groceries ----------------------------------------------------

GROCERY_CATEGORIES = [
    ("Obst & Gemüse", [
        "apfel", "äpfel", "banane", "birne", "orange", "zitrone", "limette", "traube", "beere",
        "erdbeer", "himbeer", "heidelbeer", "kirsche", "pfirsich", "nektarine", "mango", "ananas",
        "kiwi", "melone", "pflaume", "tomate", "gurke", "salat", "paprika", "zwiebel", "knoblauch",
        "kartoffel", "möhre", "karotte", "zucchini", "aubergine", "brokkoli", "blumenkohl", "kohl",
        "spinat", "lauch", "porree", "sellerie", "pilz", "champignon", "avocado", "ingwer",
        "petersilie", "schnittlauch", "basilikum", "radieschen", "rucola", "mais", "kürbis", "obst",
        "gemüse", "kräuter", "fenchel", "spargel", "rote bete",
    ]),
    ("Brot & Backwaren", [
        "brot", "brötchen", "toast", "baguette", "croissant", "brezel", "kuchen", "zwieback",
        "knäcke", "semmel", "laugen", "wrap", "tortilla",
    ]),
    ("Milchprodukte & Eier", [
        "milch", "butter", "käse", "joghurt", "quark", "sahne", "schmand", "creme fraiche",
        "crème fraîche", "frischkäse", "mozzarella", "parmesan", "feta", "ei", "eier", "margarine",
        "kefir", "buttermilch", "skyr", "gouda",
    ]),
    ("Fleisch & Fisch", [
        "fleisch", "hähnchen", "huhn", "pute", "rind", "schwein", "hack", "wurst", "schinken",
        "salami", "speck", "bacon", "würstchen", "fisch", "lachs", "thunfisch", "garnele",
        "aufschnitt", "steak", "schnitzel", "leberwurst",
    ]),
    ("Tiefkühl", [
        "tk", "tiefkühl", "eis", "speiseeis", "vanilleeis", "schokoeis", "eiscreme", "eis am stiel",
        "pizza", "pommes", "fischstäbchen", "gefroren",
    ]),
    ("Vorrat", [
        "nudel", "spaghetti", "reis", "mehl", "zucker", "salz", "öl", "essig", "linsen", "bohnen",
        "kichererbsen", "dose", "konserve", "müsli", "haferflocken", "cornflakes", "honig",
        "marmelade", "nutella", "erdnussbutter", "backpulver", "hefe", "brühe", "tomatenmark",
        "passierte", "polenta", "couscous", "quinoa", "olivenöl", "rapsöl", "sonnenblumenöl",
    ]),
    ("Gewürze & Soßen", [
        "pfeffer", "gewürz", "paprikapulver", "curry", "ketchup", "senf", "mayo", "soße", "sauce",
        "sojasauce", "zimt", "oregano", "chili", "vanille",
    ]),
    ("Getränke", [
        "wasser", "saft", "cola", "limo", "bier", "wein", "sekt", "kaffee", "tee", "sprudel",
        "schorle", "kakao", "energy", "eistee", "milchshake",
    ]),
    ("Süßes & Snacks", [
        "schokolade", "chips", "keks", "gummibär", "bonbon", "nüsse", "nuss", "cracker", "riegel",
        "popcorn", "salzstangen", "süßigkeit",
    ]),
    ("Drogerie", [
        "zahnpasta", "zahnbürste", "shampoo", "duschgel", "seife", "deo", "creme", "rasier",
        "taschentuch", "toilettenpapier", "klopapier", "watte", "pflaster", "tampon", "binde",
        "windel", "sonnencreme", "spülung",
    ]),
    ("Haushalt", [
        "spülmittel", "waschmittel", "müllbeutel", "müllsack", "küchenrolle", "schwamm", "reiniger",
        "alufolie", "frischhaltefolie", "backpapier", "batterie", "glühbirne", "spültabs", "tabs",
        "weichspüler", "kerze", "servietten",
    ]),
    ("Tierbedarf", ["katzenfutter", "hundefutter", "futter", "katzenstreu", "leckerli"]),
]

OTHER_CATEGORY = "Sonstiges"
CATEGORY_ORDER = [name for name, _words in GROCERY_CATEGORIES] + [OTHER_CATEGORY]

# The same aisles for lists written in English or French. The German names stay the keys (they are
# stored with items); category_name() shows them in the app's language. Only the app language's words
# count – "pommes" are apples in French but chips in German.
GROCERY_WORDS = {
    "en": {
        "Obst & Gemüse": ["apple", "banana", "pear", "orange", "lemon", "lime", "grape", "berry", "berries", "strawberr",
                          "raspberr", "blueberr", "cherr", "peach", "nectarine", "mango", "pineapple", "kiwi", "melon",
                          "plum", "tomato", "cucumber", "lettuce", "salad", "pepper", "onion", "garlic", "potato", "carrot",
                          "courgette", "zucchini", "aubergine", "eggplant", "broccoli", "cauliflower", "cabbage", "spinach",
                          "leek", "celery", "mushroom", "avocado", "ginger", "parsley", "chives", "basil", "radish",
                          "rocket", "arugula", "sweetcorn", "corn", "pumpkin", "fruit", "veg", "herbs", "fennel",
                          "asparagus", "beetroot"],
        "Brot & Backwaren": ["bread", "roll", "toast", "baguette", "croissant", "pretzel", "cake", "bagel", "muffin",
                             "crispbread", "wrap", "tortilla", "loaf", "wholemeal"],
        "Milchprodukte & Eier": ["milk", "butter", "cheese", "yoghurt", "yogurt", "quark", "cream", "creme fraiche",
                                 "crème fraîche", "cream cheese", "mozzarella", "parmesan", "feta", "egg", "eggs",
                                 "margarine", "kefir", "buttermilk", "skyr", "cheddar"],
        "Fleisch & Fisch": ["meat", "chicken", "turkey", "beef", "pork", "mince", "sausage", "ham", "salami", "bacon",
                            "fish", "salmon", "tuna", "prawn", "shrimp", "cold cuts", "steak", "lamb"],
        "Tiefkühl": ["frozen", "ice cream", "ice lolly", "pizza", "chips", "fries", "fish fingers", "peas"],
        "Vorrat": ["pasta", "spaghetti", "noodle", "rice", "flour", "sugar", "salt", "oil", "vinegar", "lentil", "beans",
                   "chickpea", "tin", "can", "cereal", "muesli", "oats", "porridge", "cornflakes", "honey", "jam",
                   "peanut butter", "baking powder", "yeast", "stock", "tomato paste", "passata", "couscous",
                   "quinoa", "olive oil"],
        "Gewürze & Soßen": ["spice", "paprika", "curry", "ketchup", "mustard", "mayo", "sauce", "soy sauce", "cinnamon",
                            "oregano", "chilli", "chili", "vanilla", "seasoning"],
        "Getränke": ["water", "juice", "cola", "lemonade", "beer", "wine", "prosecco", "coffee", "tea", "sparkling",
                     "cocoa", "energy drink", "iced tea", "smoothie", "squash"],
        "Süßes & Snacks": ["chocolate", "crisps", "biscuit", "cookie", "sweets", "candy", "nuts", "cracker", "bar",
                           "popcorn", "pretzels", "snack"],
        "Drogerie": ["toothpaste", "toothbrush", "shampoo", "shower gel", "soap", "deodorant", "lotion", "razor",
                     "tissues", "toilet paper", "toilet roll", "cotton", "plaster", "tampon", "pad", "nappies",
                     "diaper", "sunscreen", "conditioner"],
        "Haushalt": ["washing-up liquid", "dish soap", "detergent", "laundry", "bin bag", "trash bag", "kitchen roll",
                     "paper towel", "sponge", "cleaner", "foil", "cling film", "baking paper", "battery", "batteries",
                     "light bulb", "dishwasher", "tablets", "fabric softener", "candle", "napkins"],
        "Tierbedarf": ["cat food", "dog food", "pet food", "cat litter", "treats"],
    },
    "fr": {
        "Obst & Gemüse": ["pomme", "banane", "poire", "orange", "citron", "raisin", "fraise", "framboise", "myrtille",
                          "cerise", "pêche", "nectarine", "mangue", "ananas", "kiwi", "melon", "prune", "tomate",
                          "concombre", "salade", "laitue", "poivron", "oignon", "ail", "carotte", "courgette",
                          "aubergine", "brocoli", "chou", "épinard", "poireau", "céleri", "champignon", "avocat",
                          "gingembre", "persil", "ciboulette", "basilic", "radis", "roquette", "maïs", "potiron",
                          "citrouille", "fruit", "légume", "herbes", "fenouil", "asperge", "betterave", "pomme de terre"],
        "Brot & Backwaren": ["pain", "baguette", "croissant", "brioche", "gâteau", "biscotte", "tortilla", "viennoiserie",
                             "pain de mie"],
        "Milchprodukte & Eier": ["lait", "beurre", "fromage", "yaourt", "crème", "crème fraîche", "mozzarella",
                                 "parmesan", "feta", "œuf", "oeuf", "œufs", "oeufs", "margarine", "kéfir", "comté",
                                 "emmental", "camembert"],
        "Fleisch & Fisch": ["viande", "poulet", "dinde", "bœuf", "boeuf", "porc", "haché", "saucisse", "jambon",
                            "saucisson", "lardons", "bacon", "poisson", "saumon", "thon", "crevette", "steak", "agneau",
                            "charcuterie"],
        "Tiefkühl": ["surgelé", "glace", "pizza", "frites", "bâtonnets de poisson", "congelé"],
        "Vorrat": ["pâtes", "spaghetti", "riz", "farine", "sucre", "sel", "huile", "vinaigre", "lentilles", "haricots",
                   "pois chiches", "conserve", "boîte", "céréales", "muesli", "flocons d'avoine", "miel", "confiture",
                   "levure", "bouillon", "concentré de tomate", "coulis", "semoule", "couscous", "quinoa",
                   "huile d'olive"],
        "Gewürze & Soßen": ["poivre", "épice", "paprika", "curry", "ketchup", "moutarde", "mayonnaise", "sauce",
                            "sauce soja", "cannelle", "origan", "piment", "vanille"],
        "Getränke": ["eau", "jus", "cola", "limonade", "bière", "vin", "champagne", "café", "thé", "eau gazeuse",
                     "cacao", "sirop", "thé glacé"],
        "Süßes & Snacks": ["chocolat", "chips", "biscuit", "gâteaux secs", "bonbon", "noix", "noisettes", "cacahuètes",
                           "crackers", "barre", "pop-corn", "bretzels"],
        "Drogerie": ["dentifrice", "brosse à dents", "shampooing", "gel douche", "savon", "déodorant", "crème",
                     "rasoir", "mouchoirs", "papier toilette", "coton", "pansement", "tampon", "serviettes hygiéniques",
                     "couches", "crème solaire", "après-shampooing"],
        "Haushalt": ["liquide vaisselle", "lessive", "sacs poubelle", "essuie-tout", "éponge", "nettoyant",
                     "papier alu", "film alimentaire", "papier cuisson", "pile", "piles", "ampoule",
                     "lave-vaisselle", "tablettes", "adoucissant", "bougie", "serviettes"],
        "Tierbedarf": ["croquettes", "pâtée", "litière", "friandises"],
    },
}


# Listed so the catalogue tool sees them (shown through category_name()).
_CATEGORY_LABELS = (_("Obst & Gemüse"), _("Brot & Backwaren"), _("Milchprodukte & Eier"), _("Fleisch & Fisch"), _("Tiefkühl"),
                    _("Vorrat"), _("Gewürze & Soßen"), _("Getränke"), _("Süßes & Snacks"), _("Drogerie"), _("Haushalt"),
                    _("Tierbedarf"), _("Sonstiges"))


def category_name(category):
    """An aisle's name in the app's language (the German name is the stored key)."""
    return _(category)


def grocery_category(text):
    lowered = " " + text.lower() + " "
    # The longest matching keyword wins ("reis" over "eis"); very short
    # keywords must be whole words ("ei" is not "Eistee").
    from .i18n import language
    words_for = GROCERY_WORDS.get(language())
    best = None
    for name, german in GROCERY_CATEGORIES:
        words = words_for.get(name, []) if words_for else german
        for word in words:
            key = word.strip()
            if len(key) <= 3:
                found = re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", lowered) is not None
            else:
                found = key in lowered
            if found and (best is None or len(key) > best[1]):
                best = (name, len(key))
    return best[0] if best else OTHER_CATEGORY


def evidence_fields(sync, content):
    """Metadata of a verification record: integrity (SHA-256), when and by whom it was attached."""
    import hashlib
    import time
    return {"h": hashlib.sha256(content).hexdigest(), "at": time.time(), "by": sync.user_id}

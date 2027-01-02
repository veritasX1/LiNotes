"""Bookmarks (card 8e7f3e21): notes, headings and searches a person wants at hand. They are kept in the settings of the account
(list "marks"), encrypted and only for this person. The same rules as on Android (data/Marks.kt), see shared/lesezeichen/faelle.json."""

FIELDS = ("k", "n", "x", "q", "in")


def note(note_id):
    return {"k": "note", "n": note_id}


def heading(note_id, text):
    return {"k": "heading", "n": note_id, "x": text.strip()}


def search(query, view):
    return {"k": "search", "q": query.strip(), "in": view}


def of(settings):
    found = settings.get("marks")
    return [mark for mark in found if isinstance(mark, dict)] if isinstance(found, list) else []


def same(one, two):
    return all((one.get(field) or "") == (two.get(field) or "") for field in FIELDS)


def has(marks, mark):
    return any(same(other, mark) for other in marks)


def toggle(marks, mark):
    return [other for other in marks if not same(other, mark)] if has(marks, mark) else [*marks, mark]


def move(marks, mark, by, seen):
    """One place up (-1) or down (1) among the bookmarks to be seen; those that cannot be seen now keep their place."""
    start = next((at for at, other in enumerate(marks) if same(other, mark)), None)
    if start is None:
        return marks
    to = start + by
    while 0 <= to < len(marks) and not seen(marks[to]):
        to += by
    if not 0 <= to < len(marks):
        return marks
    rest = marks[:start] + marks[start + 1:]
    return [*rest[:to], marks[start], *rest[to:]]


def usable(mark, note_data):
    """Can this bookmark be used now? note_data(id) gives the data of a note or None. A kind of a later version is kept but not shown."""
    kind = mark.get("k")
    if kind == "search":
        return bool(str(mark.get("q") or "").strip())
    data = note_data(mark.get("n") or "") if kind in ("note", "heading") else None
    # The headings of a locked note are part of what is locked.
    return data is not None and "trashed" not in data and (kind == "note" or "enc" not in data)


def locked(marks, note_id):
    """A note was locked: the text of its headings must not stay in the settings."""
    return [mark for mark in marks if not (mark.get("k") == "heading" and mark.get("n") == note_id)]


def deleted(marks, note_id):
    """A note was deleted for good (not only put into the trash): nothing of it stays in the settings."""
    return [mark for mark in marks if not (mark.get("k") in ("note", "heading") and mark.get("n") == note_id)]

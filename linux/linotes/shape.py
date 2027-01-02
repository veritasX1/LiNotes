"""Every field an object is shown from has the kind of value it should have (card 4d037c81).

The views go through all objects at once, so one that holds something else kept the good ones from being shown. Checked in one place, where
objects are decrypted, and only for what is shown: what is stored stays as it is until somebody edits the object.

Never stricter than it has to be, for what is left out here is gone with the next edit: fields, kinds of lines and kinds of objects that are
not known here pass untouched. A new kind of value for a field below has to be entered here too.
"""

import copy

LEFT_OUT = object()
LATEST = 253402128000          # 30.12.9999: later than that no calendar goes, whatever the time zone
EARLIEST = -62000000000        # in the year 5


def text(value):
    """A number is written out, as Android does it."""
    if isinstance(value, str):
        if "\0" in value or not value.isascii() and any("\ud800" <= sign <= "\udfff" for sign in value):
            return "".join("\ufffd" if sign == "\0" or "\ud800" <= sign <= "\udfff" else sign for sign in value)     # same length: the formats stay in place
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return LEFT_OUT
    return repr(value) if isinstance(value, float) or abs(value) < 10 ** 30 else LEFT_OUT


def word(value):
    """A text that may also be unset."""
    return None if value is None else text(value)


def name(value):
    """The id of an object or a user."""
    return value if value is None or isinstance(value, str) or type(value) is int else LEFT_OUT


def between(low, high):
    def number(value):
        return value if value is None or type(value) in (int, float) and low <= value <= high else LEFT_OUT
    return number


amount = between(-10 ** 15, 10 ** 15)
moment = between(EARLIEST, LATEST)


def mark(value):
    """On or off, often as the time since when."""
    return value if value is None or isinstance(value, bool) or moment(value) is not LEFT_OUT else bool(value) or LEFT_OUT


def position(value):
    if type(value) is float and value.is_integer():
        value = int(value)
    return value if type(value) is int and 0 <= value <= 10 ** 9 else LEFT_OUT


def small(high):
    def number(value):
        if value is None:
            return None
        value = position(value)
        return value if value is LEFT_OUT else min(value, high)
    return number


def each(rule, instead=LEFT_OUT):
    """A list; what is wrong in it is left out, or replaced where the place counts."""
    def check(value):
        if value is None:
            return None
        if not isinstance(value, list):
            return LEFT_OUT
        found = [rule(entry) for entry in value]
        if all(new is old for new, old in zip(found, value)):
            return value
        found = [copy.copy(instead) if entry is LEFT_OUT and instead is not LEFT_OUT else entry for entry in found]
        return [entry for entry in found if entry is not LEFT_OUT]
    return check


def span(value):
    """A format: from, to, name. More after it: a newer one, as it is."""
    if not isinstance(value, list) or len(value) < 3 or not isinstance(value[2], str):
        return LEFT_OUT
    start, end = position(value[0]), position(value[1])
    if start is LEFT_OUT or end is LEFT_OUT:
        return LEFT_OUT
    return value if start is value[0] and end is value[1] else [start, end, *value[2:]]


def record(**rules):
    def check(value):
        if value is None:
            return None
        if not isinstance(value, dict):
            return LEFT_OUT
        changed = {}
        for key, rule in rules.items():
            if key in value and (new := rule(value[key])) is not value[key]:
                changed[key] = new
        if not changed:
            return value
        return {key: new for key, old in value.items() if (new := changed.get(key, old)) is not LEFT_OUT}
    return check


def there(rule):
    """An entry of a list that has to be something."""
    return lambda value: LEFT_OUT if value is None else rule(value)


def words(value):
    """{name: text}"""
    if value is None or isinstance(value, dict) and all(isinstance(entry, str) for entry in value.values()):
        return value
    return {key: entry for key, entry in value.items() if isinstance(entry, str)} if isinstance(value, dict) else LEFT_OUT


LINE = record(t=text, x=text, s=each(span), l=there(small(100)), f=word, n=text, m=text, u=text, dm=text, ds=text, a=word, lang=word, b=amount,
              d=amount, w=amount, r=each(there(each(text, ""))))
FILE = record(f=word, n=text, m=text, h=text, b=amount, at=moment, by=name)
STEP = record(c=name, n=text, at=moment, by=name)
TASK = record(**{"x": text, "from": text, "to": text, "k": word, "moved": each(there(record(was=text, at=moment, by=name)))})
SHOWN = {"name": text, "order": there(amount), "folder": name, "color": word, "archived": mark, "created": moment, "modified": moment}

KINDS = {
    "note": record(**{**SHOWN, "title": text, "preview": text, "body": each(there(LINE)), "trashed": mark, "pinned": mark, "day": word}),
    "folder": record(**SHOWN, parent=name, icon=word),
    "list": record(**SHOWN),
    "item": record(text=text, list=name, order=there(amount), category=word, by=name, done_by=name),
    "board": record(**SHOWN, sort=word, colors=words),
    "column": record(**SHOWN, board=name),
    "card": record(**SHOWN, board=name, column=name, title=text, notes=text, impact=text, verification=text, version=text, due=word, priority=word,
                   assignee=name, created_by=name, done_at=moment, commits=each(there(record(h=text, m=text))), files=each(there(FILE)),
                   evidence=each(there(FILE)), history=each(there(STEP))),
    "plan": record(**SHOWN, mode=word, cols=record(type=word, labels=each(text, ""), count=small(1000), start=word), rows=each(text, ""),
                   cells=each(there(each(record(x=text, k=word), None)), []), rot=record(people=each(text, ""), start=word), tasks=each(there(TASK))),
    "share": record(name=text, target=name, moved_to=name),
}


def shown(kind, data):
    """[data] itself when everything in it is as it should be, otherwise a copy without what is wrong."""
    check = KINDS.get(kind) if isinstance(kind, str) else None
    return check(data) if check else data

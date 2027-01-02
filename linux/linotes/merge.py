"""Two versions of one object, changed at the same time from the same starting point: put them together so that
nobody's text is lost (card bb77f3d7). Pure data, no GTK, no network. Android's Merge.kt does exactly the same –
shared/konflikte/faelle.json holds the cases both must pass.

merge() returns (data, copy). copy=True: something could not be combined – data then holds THEIR version of it, and the
caller keeps MINE as a second object marked "(Konflikt)"."""

import copy as copying
import json

_MISSING = object()
# Longer texts, combined line by line. If the same lines were changed on both sides, both versions stay in the text.
LONG_TEXTS = {"notes", "impact", "verification"}
# One-line texts: "theirs / mine".
SHORT_TEXTS = {"title", "name", "text"}
# The later time counts.
TIMES = {"modified"}
# A plan's table only makes sense as a whole once rows or columns were added, removed or renamed.
TABLE = ("mode", "cols", "rows", "cells")
# Fields that belong together: changed on both sides, mine count together.
TOGETHER = {"card": ("column", "done_at"), "item": ("done", "done_by")}


def hunk(base, new):
    """The one stretch in which two lists differ: (start, end in base, new content)."""
    start = 0
    while start < len(base) and start < len(new) and base[start] == new[start]:
        start += 1
    tail = 0
    while tail < len(base) - start and tail < len(new) - start and base[-1 - tail] == new[-1 - tail]:
        tail += 1
    return start, len(base) - tail, new[start:len(new) - tail]


def merge_list(base, mine, theirs):
    """Lists whose changes do not touch each other, or None. Added at the same place: theirs, then mine."""
    if mine == theirs or mine == base:
        return list(theirs)
    if theirs == base:
        return list(mine)
    if len(base) == len(mine) == len(theirs):
        result = []
        for before, own, other in zip(base, mine, theirs):
            if own == before or own == other:
                result.append(other)
            elif other == before:
                result.append(own)
            else:
                return None
        return result
    m_start, m_end, m_new = hunk(base, mine)
    t_start, t_end, t_new = hunk(base, theirs)
    if t_end <= m_start:
        return base[:t_start] + t_new + base[t_end:m_start] + m_new + base[m_end:]
    if m_end <= t_start:
        return base[:m_start] + m_new + base[m_end:t_start] + t_new + base[t_end:]
    return None


def merge_text(base, mine, theirs, marker):
    lines = merge_list(base.split("\n"), mine.split("\n"), theirs.split("\n")) if base else None
    if lines is not None:
        return "\n".join(lines)
    if not mine or mine in theirs:
        return theirs
    if not theirs or theirs in mine:
        return mine
    return f"{theirs}\n\n{marker}\n{mine}"


def merge_short(mine, theirs):
    if not mine or mine in theirs:
        return theirs
    if not theirs or theirs in mine:
        return mine
    return f"{theirs} / {mine}"


def identity(entry):
    """Files are known by their reference, everything else by its whole content."""
    return "f:" + str(entry["f"]) if isinstance(entry, dict) and entry.get("f") else json.dumps(entry, sort_keys=True, ensure_ascii=False)


def merge_entries(base, mine, theirs):
    """Lists used as collections (files, evidence, history): additions of both, removals of both."""
    before, own, other = ({identity(entry): entry for entry in entries} for entries in (base, mine, theirs))
    result = []
    for key, entry in other.items():
        if key in before and key not in own:
            continue   # removed here
        changed_here = key in own and own[key] != before.get(key)
        result.append(own[key] if changed_here else entry)
    return result + [entry for key, entry in own.items() if key not in before and key not in other]


def merge_history(base, mine, theirs):
    entries = merge_entries(base, mine, theirs)
    return sorted(entries, key=lambda entry: entry.get("at") or 0) if all(isinstance(entry, dict) for entry in entries) else entries


def merge(kind, base, mine, theirs, marker):
    """[base]: what both started from; None if unknown. [marker]: the word that marks a second version in a text."""
    origin = base or {}
    group = ("body", "enc") if kind == "note" else TABLE if kind == "plan" else ()
    result, copy = {}, False
    for key in list(theirs) + [key for key in mine if key not in theirs]:
        if key in group:
            continue
        before, own, other = (part.get(key, _MISSING) for part in (origin, mine, theirs))
        value, unresolved = _merge_value(key, before, own, other, marker)
        copy = copy or unresolved
        if value is not _MISSING:
            result[key] = value
    if kind in TOGETHER:
        before, own, other = (_pick(TOGETHER[kind], data) for data in (origin, mine, theirs))
        for key in TOGETHER[kind]:
            result.pop(key, None)
        result.update(other if own in (before, other) else own)
    if group:
        part, unresolved = _merge_group(kind, group, origin, mine, theirs)
        result.update(part)
        copy = copy or unresolved
        if kind == "note":
            # A locked note's title belongs to its content.
            source = mine if part == _pick(group, mine) and part != _pick(group, theirs) else theirs
            result.pop("title", None)
            if "title" in source:
                result["title"] = source["title"]
    return copying.deepcopy(result), copy


def _pick(group, data):
    return {key: data[key] for key in group if key in data}


def _merge_group(kind, group, base, mine, theirs):
    before, own, other = (_pick(group, data) for data in (base, mine, theirs))
    if own == other or own == before:
        return other, False
    if other == before:
        return own, False
    if kind == "note":
        if all(set(part) == {"body"} for part in (before, own, other)):
            body = merge_list(before["body"], own["body"], other["body"])
            if body is not None:
                return {"body": body}, False
        return other, True
    # Plan: only cells changed, the table itself is the same everywhere – cell by cell.
    if before and all({k: v for k, v in part.items() if k != "cells"} == {k: v for k, v in before.items() if k != "cells"} for part in (own, other)):
        cells = _merge_cells(before.get("cells"), own.get("cells"), other.get("cells"))
        if cells is not None:
            return dict(other, cells=cells), False
    return other, True


def _merge_cells(base, mine, theirs):
    if not all(isinstance(part, list) for part in (base, mine, theirs)) or not len(base) == len(mine) == len(theirs):
        return None
    rows = []
    for before, own, other in zip(base, mine, theirs):
        if own == before or own == other:
            rows.append(other)
        elif other == before:
            rows.append(own)
        else:
            row = _merge_cells(before, own, other)
            if row is None:
                return None
            rows.append(row)
    return rows


def _merge_value(key, before, own, other, marker):
    if own == other or own == before:
        return other, False
    if other == before:
        return own, False
    if key in TIMES and all(isinstance(value, (int, float)) for value in (own, other)):
        return max(own, other), False
    if isinstance(own, str) and isinstance(other, str):
        if key in LONG_TEXTS:
            return merge_text(before if isinstance(before, str) else "", own, other, marker), False
        if key in SHORT_TEXTS:
            return merge_short(own, other), False
    if key in LONG_TEXTS | SHORT_TEXTS:
        # One side emptied the text, the other wrote on: the written one stays.
        return (own if isinstance(own, str) else other), False
    if isinstance(own, dict) and isinstance(other, dict):
        origin = before if isinstance(before, dict) else {}
        result, copy = {}, False
        for inner in list(other) + [inner for inner in own if inner not in other]:
            value, unresolved = _merge_value(inner, *(part.get(inner, _MISSING) for part in (origin, own, other)), marker)
            copy = copy or unresolved
            if value is not _MISSING:
                result[inner] = value
        return result, copy
    if isinstance(own, list) and isinstance(other, list):
        origin = before if isinstance(before, list) else []
        if key == "history":
            return merge_history(origin, own, other), False
        if key in ("files", "evidence", "aliases", "marks"):
            return merge_entries(origin, own, other), False
        merged = merge_list(origin, own, other)
        return (other, True) if merged is None else (merged, False)
    return own, False   # a single value (color, due date, order, person …): the later one counts, as before

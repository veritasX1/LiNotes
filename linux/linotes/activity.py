"""Changes by others in shared notes (like Apple's highlights and activity): what I saw last
of each shared note is remembered on this device; newer changes by someone else are marked.
Of the text only a fingerprint per line is kept, made with a key of the account: enough to compare, nothing to read."""

import hashlib
import hmac
import time

from . import model, uiprefs

KEY = "seen_notes"


def _seen():
    return uiprefs.get(KEY, {})


def since():
    """Notes I have never opened count as new only for changes after this feature arrived."""
    first = uiprefs.get("activity_since")
    if first is None:
        first = time.time()
        uiprefs.put("activity_since", first)
    return first


def fingerprints(note_id, lines, key):
    """The note's id is part of it, so the same line in two notes does not look the same."""
    own = hmac.new(key, f"linotes seen {note_id}".encode(), hashlib.sha256).digest()
    return [hmac.new(own, line.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:24] for line in lines]


def remember(note, blocks, key):
    """I have seen this version (opened it, or saved it myself). Of a locked note only when: the account's key
    must not tell anything about what the notes password protects."""
    if not note.get("share"):
        return
    seen = _seen()
    seen[note["id"]] = {"t": model.modified(note)}
    if key and not note["data"].get("enc"):
        seen[note["id"]]["h"] = fingerprints(note["id"], model.block_lines(blocks), key)
    uiprefs.put(KEY, seen)


def forget_text(key, locked=lambda note_id: False):
    """Up to 2.3 the text itself was kept, readable for everyone with this file."""
    seen = _seen()
    if not any("l" in entry for entry in seen.values()):
        return
    for note_id, entry in seen.items():
        lines = entry.pop("l", None)
        if lines is not None and not locked(note_id):
            entry["h"] = fingerprints(note_id, lines, key)
    uiprefs.put(KEY, seen)


def forget_all():
    """Signed out or another account: nothing of the one before stays."""
    uiprefs.remove(KEY, "activity_since", "mentions_seen")


def changed_by_other(note, me):
    return bool(note.get("share")) and note.get("updated_by") not in (None, 0, me)


def unread(note, me):
    """A dot in the list: someone else changed it since I looked (Apple: the blue dot)."""
    if not changed_by_other(note, me) or note["data"].get("trashed"):
        return False
    snapshot = _seen().get(note["id"])
    return model.modified(note) > (snapshot["t"] if snapshot else since()) + 1


def changes(note, blocks, me, key):
    """Lines changed by someone else since my last view (None: nothing to show)."""
    snapshot = _seen().get(note["id"])
    if snapshot is None or "h" not in snapshot or not key or note["data"].get("enc") or not unread(note, me):
        return None
    lines = model.changed_lines(snapshot["h"], fingerprints(note["id"], model.block_lines(blocks), key))
    return lines or None

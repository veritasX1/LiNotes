"""Card bdbca841: whatever takes something away for good goes through here. Lists, boards, cards and plans have no „Zuletzt gelöscht“, and deleting
reaches everyone they are shared with – so it is asked first, by name and number. One entry of a list goes at once and can be taken back for a few
seconds. The twin of Android's ui/Deleting.kt, same words."""

import time

from . import model
from .dialogs import confirm
from .i18n import _, ngettext

UNDO_SECONDS = 10


def contents_of(sync, obj):
    """What goes along with [obj]; the question counts exactly what delete_with_contents() deletes."""
    kind, identifier = obj["kind"], obj["id"]
    if kind == "board":
        return [one for one in sync.objects("card") + sync.objects("column") if one["data"].get("board") == identifier]
    if kind == "column":
        return [one for one in sync.objects("card") if one["data"].get("column") == identifier]
    if kind == "list":
        return [one for one in sync.objects("item") if one["data"].get("list") == identifier]
    if kind == "folder":
        return [one for one in map(sync.get, model.folder_descendants(sync, identifier)) if one]
    return []


def delete_with_contents(sync, obj):
    if obj["kind"] == "folder":
        # All its notes go to „Zuletzt gelöscht“. Lists, boards and plans have no trash: they stay, just without a folder.
        doomed = model.folder_descendants(sync, obj["id"]) | {obj["id"]}
        for note in sync.objects("note"):
            if note["data"].get("folder") in doomed and not note["data"].get("trashed"):
                sync.update(note["id"], notify=False, trashed=time.time())
        for one in sync.objects("list") + sync.objects("board") + sync.objects("plan"):
            if one["data"].get("folder") in doomed:
                sync.update(one["id"], notify=False, folder=None)
    for one in contents_of(sync, obj):
        sync.delete(one["id"], notify=False)
    sync.delete(obj["id"])


def short_name(name, most=60):
    """Long names are cut inside the quotes."""
    return name if len(name) <= most else name[:most - 1].rstrip() + "…"


def name_of(obj):
    """A card has a title, and everything can be without one."""
    name = str(obj["data"].get("title" if obj["kind"] == "card" else "name") or "").strip()
    return short_name(name or {"board": _("Board"), "column": _("Spalte"), "list": _("Liste"), "plan": _("Plan"),
                               "folder": ngettext("Ordner", "Ordner", 1)}.get(obj["kind"], _("Karte")))


def delete_title(sync, obj):
    name, shared = name_of(obj), bool(obj.get("share"))
    kind = obj["kind"]
    if kind == "board":
        return _("Geteiltes Board „{name}“ löschen?", name=name) if shared else _("Board „{name}“ löschen?", name=name)
    if kind == "column":
        return _("Spalte „{name}“ löschen?", name=name)
    if kind == "list":
        return _("Geteilte Liste „{name}“ löschen?", name=name) if shared else _("Liste „{name}“ löschen?", name=name)
    if kind == "plan":
        return _("Geteilten Plan „{name}“ löschen?", name=name) if shared else _("Plan „{name}“ löschen?", name=name)
    if kind == "folder":
        if not contents_of(sync, obj):
            return _("Geteilten Ordner „{name}“ löschen?", name=name) if shared else _("Ordner „{name}“ löschen?", name=name)
        return _("Geteilten Ordner „{name}“ und seine Unterordner löschen?", name=name) if shared else _("Ordner „{name}“ und seine Unterordner löschen?", name=name)
    return _("Karte „{name}“ löschen?", name=name)


def delete_message(sync, obj):
    """What is gone then, in one sentence of its own for each case – sentences put together read wrong in other languages (card 220208cf)."""
    shared, kind = bool(obj.get("share")), obj["kind"]
    n = sum(one["kind"] in ("card", "item") for one in contents_of(sync, obj))
    if kind == "board":
        if n == 0:
            return _("Das Board wird endgültig gelöscht, auch bei allen, mit denen es geteilt ist.") if shared else _("Das Board wird endgültig gelöscht.")
        if shared:
            return ngettext("Das Board und seine Karte werden endgültig gelöscht, auch bei allen, mit denen es geteilt ist.",
                            "Das Board und seine {n} Karten werden endgültig gelöscht, auch bei allen, mit denen es geteilt ist.", n)
        return ngettext("Das Board und seine Karte werden endgültig gelöscht.", "Das Board und seine {n} Karten werden endgültig gelöscht.", n)
    if kind == "column":
        if n == 0:
            return _("Die Spalte wird endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.") if shared else _("Die Spalte wird endgültig gelöscht.")
        if shared:
            return ngettext("Die Spalte und ihre Karte werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.",
                            "Die Spalte und ihre {n} Karten werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", n)
        return ngettext("Die Spalte und ihre Karte werden endgültig gelöscht.", "Die Spalte und ihre {n} Karten werden endgültig gelöscht.", n)
    if kind == "list":
        if n == 0:
            return _("Die Liste wird endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.") if shared else _("Die Liste wird endgültig gelöscht.")
        if shared:
            return ngettext("Die Liste und ihr Eintrag werden endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.",
                            "Die Liste und ihre {n} Einträge werden endgültig gelöscht, auch bei allen, mit denen sie geteilt ist.", n)
        return ngettext("Die Liste und ihr Eintrag werden endgültig gelöscht.", "Die Liste und ihre {n} Einträge werden endgültig gelöscht.", n)
    if kind == "plan":
        return _("Der Plan wird endgültig gelöscht, auch bei allen, mit denen er geteilt ist.") if shared else _("Der Plan wird endgültig gelöscht.")
    if kind == "folder":
        return folder_message(sync, obj, shared)
    proof = len(obj["data"].get("evidence") or [])
    if proof == 0:
        return _("Die Karte wird endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.") if shared else _("Die Karte wird endgültig gelöscht.")
    if shared:
        return ngettext("Die Karte und ihr Nachweis werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.",
                        "Die Karte und ihre {n} Nachweise werden endgültig gelöscht, auch bei allen, mit denen das Board geteilt ist.", proof)
    return ngettext("Die Karte und ihr Nachweis werden endgültig gelöscht.", "Die Karte und ihre {n} Nachweise werden endgültig gelöscht.", proof)


def folder_message(sync, folder, shared):
    inside = model.folder_descendants(sync, folder["id"]) | {folder["id"]}

    def count(kind):
        return sum(one["data"].get("folder") in inside and not one["data"].get("trashed") for one in sync.objects(kind))
    notes = count("note")
    only = not any(count(kind) for kind in ("list", "board", "plan"))
    if shared and not notes and not only:
        return _("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Listen, Boards und Pläne bleiben ohne Ordner erhalten.")
    if shared and not notes:
        return _("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist.")
    if shared:
        return ngettext("Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
                        "Der Ordner verschwindet auch bei allen, mit denen er geteilt ist. {n} Notizen daraus liegen danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.", notes)
    if not notes and len(inside) == 1 and only:
        return _("Der Ordner ist leer.")
    if not notes:
        return _("Darin sind keine Notizen. Listen, Boards und Pläne bleiben ohne Ordner erhalten.")
    return ngettext("Eine Notiz daraus liegt danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.",
                    "{n} Notizen daraus liegen danach 30 Tage in „Zuletzt gelöscht“. Listen, Boards und Pläne bleiben ohne Ordner erhalten.", notes)


def _ask(parent, sync, title, message, act):
    """The question; its words are made anew with every change, something may come in meanwhile."""
    def again(_ids):
        dialog.set_heading(title())
        dialog.set_body(message())
    dialog = confirm(parent, title(), message(), _("Löschen"), act)
    sync.listeners.append(again)
    dialog.connect("closed", lambda _dialog: again in sync.listeners and sync.listeners.remove(again))
    return dialog


def ask_delete(parent, sync, obj, then=None):
    """[then]() once it is gone."""
    def now():
        return sync.get(obj["id"]) or obj

    def act():
        if sync.get(obj["id"]) is not None:
            delete_with_contents(sync, now())
        if then:
            then()
    return _ask(parent, sync, lambda: delete_title(sync, now()), lambda: delete_message(sync, now()), act)


def ask_clear_done(parent, sync, shopping):
    def done():
        return [item for item in contents_of(sync, shopping) if item["data"].get("done")]
    if not done():
        return None

    def message():
        n = len(done())
        if shopping.get("share"):
            return ngettext("{n} Eintrag wird endgültig gelöscht, auch bei allen, mit denen die Liste geteilt ist.",
                            "{n} Einträge werden endgültig gelöscht, auch bei allen, mit denen die Liste geteilt ist.", n)
        return ngettext("{n} Eintrag wird endgültig gelöscht.", "{n} Einträge werden endgültig gelöscht.", n)

    def act():
        for item in done():
            sync.delete(item["id"], notify=False)
        sync.emit({shopping["id"]})
    return _ask(parent, sync, lambda: _("Erledigte in „{name}“ löschen?", name=name_of(shopping)), message, act)


def delete_item(window, sync, item_id):
    """One entry of a list: gone at once, with a way back. It comes back as a new entry – the old one may be deleted on the server already."""
    kept = sync.get(item_id)
    if kept is None:
        return
    sync.delete(item_id)

    def back():
        if sync.get(kept["data"].get("list") or "") is not None:          # the list itself may be gone by now
            sync.put("item", kept["data"], kept.get("share"))
    window.undo_toast(_("„{name}“ gelöscht", name=short_name(str(kept["data"].get("text") or ""), 40)), back)


def ask_remove(parent, name, message, act):
    """For a part of something that stays: a row, a column, a task, an attachment."""
    return confirm(parent, _("„{name}“ löschen?", name=short_name(name)), message, _("Löschen"), act)

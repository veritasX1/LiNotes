"""Abgelehnte und strittige Änderungen gehen nicht verloren (Karte 8c843b1c).
Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_rejected.py"""

import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
atexit.register(shutil.rmtree, TMP, True)
os.environ["XDG_DATA_HOME"] = os.path.join(TMP, "data")
os.environ["XDG_CACHE_HOME"] = os.path.join(TMP, "cache")
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "server"))

from linotes import api, e2e, sync  # noqa: E402
from linotes_server.app import create_app  # noqa: E402

KEYS = {}
sync.store_credentials = lambda server, username, token, secret: KEYS.update({(server, username): (token, secret)})
sync.load_credentials = lambda server, username: KEYS.get((server, username), (None, None))
sync.clear_credentials = lambda server, username: KEYS.pop((server, username), None)
sync.store_spare_key = lambda server, username, key: KEYS.update({(server, username + "#notizen"): key})
sync.load_spare_key = lambda server, username: KEYS.get((server, username + "#notizen"))
sync.clear_spare_key = lambda server, username: KEYS.pop((server, username + "#notizen"), None)

APP = create_app(os.path.join(TMP, "server"))
CLIENT = APP.test_client()


class Net(api.Api):
    """The real client, but its requests go straight into the server. [fail]: {path start: error} to raise."""
    fail = {}

    def request(self, method, path, body=None, timeout=20, raw=False, content_type=None, length=None):
        for start, error in list(Net.fail.items()):
            if path.startswith(start):
                raise error
        headers = {"Authorization": "Bearer " + self.token} if self.token else {}
        if content_type is None:
            answer = CLIENT.open(path, method=method, json=body, headers=headers)
        else:
            answer = CLIENT.open(path, method=method, data=b"".join(body), content_type=content_type, headers=headers)
        if answer.status_code >= 400:
            raise api.ApiError(answer.status_code, (answer.get_json(silent=True) or {}).get("error", "error"))
        return answer.data if raw else json.loads(answer.data or b"{}")


sync.Api = Net


def engine(name):
    """Every person has a computer (folder) of their own."""
    folder = Path(TMP) / name
    sync.DATA_DIR, sync.LOCAL_FILES, sync.CACHE_DIR = folder, folder / "local-files", folder / "cache"
    return sync.SyncEngine()


def register(username):
    account, identity = e2e.Account.create(), e2e.Identity()
    answer = Net("http://test").register(APP.store.create_invite(), username, username.title(), account.auth,
                                         identity.export_sealed(account), "test")
    return answer, account


def person(username):
    made = engine(username)
    answer, account = register(username)
    made.sign_in("http://test", answer, account)
    return made


def push(e):
    for _ in range(10):
        if e.next_batch():
            e.push_once()


def text(*lines):
    return {"body": [{"t": "body", "x": line} for line in lines]}


def bodies(e):
    return sorted(" / ".join(b["x"] for b in n["data"]["body"]) for n in e.objects("note"))


def shared_note(a, b, *lines):
    a.pull_once()
    note = a.put("note", text(*lines), notify=False)
    a.set_sharing(note["id"], [b.user_id])
    push(a)
    b.pull_once()
    assert b.get(note["id"]), "geteilt"
    return note["id"]


def test_too_large():
    a = person("gross")
    small = a.put("note", text("Klein"), notify=False)
    big = a.put("note", text("Groß", "x" * (7 * 1024 * 1024)), notify=False)
    push(a)
    assert small["id"] in a.state["remote"] and big["id"] not in a.state["remote"]
    assert [(r[0], r[2], r[3]) for r in a.rejected()] == [(big["id"], "Groß", "too-large")]
    assert a.get(big["id"])["data"]["body"][1]["x"].startswith("xxx")
    # Survives a restart; is not sent again and again; a shorter version goes through.
    a.save()
    again = engine("gross")
    assert again.restore() and again.rejected() and again.get(big["id"])
    assert not again.next_batch()
    again.update(big["id"], notify=False, **text("Groß", "kurz"))
    push(again)
    assert not again.rejected() and not again.state["pending"]


def test_discard():
    a = person("verwerfen")
    note = a.put("note", text("Alt"), notify=False)
    push(a)
    a.update(note["id"], notify=False, **text("Neu", "x" * (7 * 1024 * 1024)))
    push(a)
    assert a.rejected()
    a.discard_rejected(note["id"])
    assert not a.rejected() and bodies(a) == ["Alt"]


def test_portions():
    """Many large notes do not fit into one request – before, nothing at all was sent any more."""
    a = person("viele")
    usual = APP.config["MAX_CONTENT_LENGTH"], sync.BATCH_BYTES
    APP.config["MAX_CONTENT_LENGTH"], sync.BATCH_BYTES = 1000_000, 300_000   # same proportions, less memory
    for number in range(9):
        a.put("note", text(f"N{number}", "y" * 120_000), notify=False)
    push(a)
    APP.config["MAX_CONTENT_LENGTH"], sync.BATCH_BYTES = usual
    assert not a.state["pending"] and len(a.state["remote"]) == 9
    # A server in front that takes less: smaller portions.
    real, calls = Net.push, []

    def narrow(self, changes, *known):
        calls.append(len(changes))
        if len(changes) > 2:
            raise api.ApiError(413, "too-large")
        return real(self, changes, *known)
    Net.push = narrow
    try:
        for number in range(6):
            a.put("note", text(f"K{number}"), notify=False)
        push(a)
    finally:
        Net.push = real
    assert calls[0] == 6 and not a.state["pending"]


def test_conflict_without_answer():
    a, b = person("erika"), person("bernd")
    note = shared_note(a, b, "Plan", "alt")
    b.update(note, notify=False, **text("Plan", "von Bernd"))
    push(b)
    a.update(note, notify=False, **text("Plan", "von Erika"))
    for error in (api.OfflineError(), api.ApiError(503, "error")):
        Net.fail = {"/api/objects/": error}
        try:
            a.push_once()
            raise AssertionError("Fehler verschluckt")
        except api.ApiError as raised:
            assert raised is error
        finally:
            Net.fail = {}
        assert bodies(a) == ["Plan / von Erika"] and len(a.state["pending"]) == 1
    push(a)
    assert bodies(a) == ["Plan (Konflikt) / von Erika", "Plan / von Bernd"]
    b.pull_once()
    assert bodies(b) == bodies(a)


def test_typed_while_sending():
    a, b = person("carla"), person("dora")
    note = shared_note(a, b, "Plan", "alt")
    b.update(note, notify=False, **text("Plan", "von Dora"))
    push(b)
    a.update(note, notify=False, **text("Plan", "erst"))
    real = Net.get_object

    def slow(self, object_id):
        a.update(note, notify=False, **text("Plan", "erst und noch mehr"))
        return real(self, object_id)
    Net.get_object = slow
    try:
        a.push_once()
    finally:
        Net.get_object = real
    push(a)
    assert bodies(a) == ["Plan (Konflikt) / erst und noch mehr", "Plan / von Dora"]


def test_removed_from_share():
    a, b = person("emma"), person("finn")
    for first in ("pull", "push"):
        note = shared_note(a, b, "Liste " + first, "alt")
        a.set_sharing(note, [])
        push(a)
        b.update(note, notify=False, **text("Liste " + first, "Finns Zeile"))
        if first == "push":
            push(b)
        b.pull_once()
        push(b)
        assert b.get(note) is None and not b.state["pending"], first
        assert f"Liste {first} (Konflikt) / Finns Zeile" in bodies(b), bodies(b)
        assert b.rescued, first
        b.rescued.clear()
    # A mere move leaves no copy.
    board = a.put("board", {"name": "Board"}, notify=False)
    card = a.put("card", {"board": board["id"], "title": "Karte", "notes": "x", "order": 1}, notify=False)
    a.set_sharing(board["id"], [b.user_id])
    push(a)
    b.pull_once()
    before = bodies(b)
    a.set_sharing(board["id"], [])
    push(a)
    b.update(card["id"], notify=False, order=5)
    b.pull_once()
    assert bodies(b) == before and not b.rescued


def test_connect_is_one_step():
    local = engine("lokal")
    local.start_local("Lokal")
    local.put("folder", {"name": "Notizen", "order": 0}, None, "notes--1", notify=False)
    picture = local.upload_file(b"Bild")
    local.put("note", {"folder": "notes--1", "body": [{"t": "body", "x": "Mit Bild"}, {"t": "image", "f": picture}]}, notify=False)
    local.save()
    answer, account = register("lokal")
    for path in ("/api/sync", "/api/files"):
        Net.fail = {path: api.OfflineError()}
        try:
            local.connect_local("http://test", answer, account)
            raise AssertionError("Fehler verschluckt")
        except api.OfflineError:
            pass
        finally:
            Net.fail = {}
        assert local.is_local and len(local.objects("note")) == 1, path
        again = engine("lokal")
        assert again.is_local and again.restore() and len(again.objects("note")) == 1, path
        assert len(list(sync.LOCAL_FILES.iterdir())) == 1, path
    # The disk is full at the last moment: still nothing changed.
    real = local.save
    local.save = lambda: (_ for _ in ()).throw(OSError("voll"))
    try:
        local.connect_local("http://test", answer, account)
        raise AssertionError("Fehler verschluckt")
    except OSError:
        pass
    local.save = real
    assert local.is_local and engine("lokal").restore()
    local.connect_local("http://test", answer, account)
    push(local)
    note = local.objects("note")[0]
    assert not local.is_local and note["data"]["folder"] == f"notes-{local.user_id}"
    assert note["data"]["body"][1]["f"].startswith("local:") is False
    assert not list(sync.LOCAL_FILES.iterdir()) and ("", "") not in KEYS
    assert engine("lokal").restore()


def test_vault_check_needs_an_answer():
    local = engine("tresor")
    local.start_local("Tresor")
    local.put("vault", {"salt": "x"}, None, "vault--1", notify=False)
    local.put("note", {"enc": {"n": "", "c": ""}, "title": "Zu"}, notify=False)
    answer, account = register("tresor")
    Net.fail = {"/api/objects/": api.OfflineError()}
    try:
        local.connect_local("http://test", answer, account)
        raise AssertionError("ohne Antwort weitergemacht")
    except api.OfflineError:
        assert local.is_local
    finally:
        Net.fail = {}


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(name, "gut")

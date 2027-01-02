"""Offline-first, end-to-end encrypted synchronisation (protocol v2).

The server only ever sees encrypted objects. This engine keeps the
encrypted server copies in a local state file, decrypts them into memory
for the UI, encrypts local edits before queueing them, and manages shares
(the keys that let other accounts read shared containers).

UI-facing object format (plain):
    {"id", "kind", "share", "space", "owner", "data", "deleted",
     "version", "updated", "updated_by"}
where "space" is "shared" if the object belongs to a share, else "private".
"""

import base64
import copy
import hashlib
import json
import os
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import gi

gi.require_version("Secret", "1")

from gi.repository import GLib, Secret

from . import e2e
from .filestore import FileStore, plain_name, within
from .api import Api, ApiError, OfflineError
from . import marks, model, shape, vault
from .i18n import _
from .merge import merge


DATA_DIR = Path(GLib.get_user_data_dir()) / "linotes"
LOCAL_FILES = DATA_DIR / "local-files"
# User id while LiNotes is used without a server.
LOCAL_USER = -1
CACHE_DIR = Path(GLib.get_user_cache_dir()) / "linotes"

SECRET_SCHEMA = Secret.Schema.new(
    "io.github.veritasx1.LiNotes.v2",
    Secret.SchemaFlags.NONE,
    {"server": Secret.SchemaAttributeType.STRING, "username": Secret.SchemaAttributeType.STRING},
)

# Container kinds whose children follow their share.
# What an object lies in: shown only together with it (card e83048c3).
CONTAINERS = {"item": ("list",), "column": ("board",), "card": ("column", "board")}
CHILDREN = {"folder": ("note", "folder"), "list": ("item", "list"), "board": (("column", "card"), "board")}


def new_id():
    return uuid.uuid4().hex


def device_name():
    return _("Ubuntu ({gethostname})", gethostname=socket.gethostname())


def store_credentials(server, username, token, secret):
    value = json.dumps({"token": token, "secret": e2e.b64(secret)})
    Secret.password_store_sync(
        SECRET_SCHEMA, {"server": server, "username": username},
        Secret.COLLECTION_DEFAULT, _("LiNotes ({username})", username=username), value, None,
    )


def load_credentials(server, username):
    value = Secret.password_lookup_sync(SECRET_SCHEMA, {"server": server, "username": username}, None)
    if not value:
        return None, None
    data = json.loads(value)
    return data["token"], e2e.unb64(data["secret"])


def clear_credentials(server, username):
    Secret.password_clear_sync(SECRET_SCHEMA, {"server": server, "username": username}, None)


def _spare_place(server, username):
    return {"server": server, "username": username + "#notizen"}


def store_spare_key(server, username, key):
    Secret.password_store_sync(SECRET_SCHEMA, _spare_place(server, username), Secret.COLLECTION_DEFAULT,
                               _("LiNotes ({username})", username=username), e2e.b64(key), None)


def load_spare_key(server, username):
    value = Secret.password_lookup_sync(SECRET_SCHEMA, _spare_place(server, username), None)
    return e2e.unb64(value) if value else None


def clear_spare_key(server, username):
    Secret.password_clear_sync(SECRET_SCHEMA, _spare_place(server, username), None)


class VaultConflict(Exception):
    """Both the device and the account have a notes password."""


def remap_id(object_id, uid):
    """notes--1 -> notes-7, board--1-offen -> board-7-offen (see LOCAL_USER)."""
    for prefix in ("notes", "list", "board", "vault", "settings", "contacts", "day"):
        local = f"{prefix}-{LOCAL_USER}"
        if object_id == local or object_id.startswith(local + "-"):
            return f"{prefix}-{uid}" + object_id[len(local):]
    return object_id


def remap_data(value, mapping, uid):
    if isinstance(value, dict):
        return {k: (uid if k in ("by", "created_by", "assignee") and v == LOCAL_USER else remap_data(v, mapping, uid))
                for k, v in value.items()}
    if isinstance(value, list):
        return [remap_data(v, mapping, uid) for v in value]
    if isinstance(value, str):
        return mapping.get(value, value)
    return value


def fields(value):
    """What an object holds: names and values, nothing else."""
    if not isinstance(value, dict):
        raise TypeError(f"{type(value).__name__} statt Verzeichnis")
    return value


def empty_state(server=""):
    return {"server": server, "user": None, "users": [], "cursor": 0, "remote": {},
            "pending": [], "identity": None, "member_shares": [], "spare": {},
            "epochs": [], "lost_shares": [], "files_again": []}


def memory_dir():
    """For readable copies of attachments (filestore.py): in memory, only this user. Every profile (cache folder) has its own, so
    that a second one, or a test, never clears away what LiNotes shows."""
    return Path(GLib.get_user_runtime_dir()) / f"linotes-{hashlib.sha256(str(CACHE_DIR).encode()).hexdigest()[:12]}"


EMIT_PAUSE_MS = 250
# Reading everything again is a lot of work: not again and again, whatever the server says.
REWIND_PAUSE = 60
UNKNOWN_PAUSE = 60          # seconds between two tries while the server does not know the sign-in
# One request carries at most this much (the server takes 26 MB; a single object may have 8 MB).
BATCH_BYTES = 8 * 1024 * 1024
# Fields of a pending change that stay on this computer.
LOCAL_FIELDS = {"updated", "ancestor", "rejected", "sent"}
# Kinds for which the server is asked to report every change made meanwhile, also my own from another device
# (card bb77f3d7). Not the notes password: two of them cannot be combined.
STRICT_KINDS = {"note", "card", "item", "column", "list", "board", "folder", "plan", "settings", "contacts"}


def fingerprint_of(change):
    """Recognizes a version already sent whose answer never arrived."""
    return hashlib.sha256(json.dumps([change["data"], change.get("share")], sort_keys=True).encode()).hexdigest()


def same_but_sorted(one, other):
    """Whether two versions of an object say the same: put into another place only (card e83048c3)."""
    def rest(data):
        return {key: value for key, value in data.items() if key not in ("order", "modified")}
    return rest(one) == rest(other)


class LockedDamaged(Exception):
    """A locked note that no key opens; [note]: which."""
    def __init__(self, note):
        super().__init__(note["id"])
        self.note = note


class SyncEngine:

    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = DATA_DIR / "state-v2.json"
        self.previous_path = DATA_DIR / "state-v2.previous.json"
        self.batch_limit = 200
        self.kept_copies = []       # titles of copies made because two versions could not be combined (card bb77f3d7)
        self.fallen = {}            # lists, boards and columns deleted since the start → what they were (card e83048c3)
        self.rescued = []           # titles of copies made because the original is out of reach (card 8c843b1c)
        self.load_problem = None    # "previous" / "lost": the local file was damaged (card a8302e6f)
        self.lock = threading.RLock()
        self.save_lock = threading.Lock()
        self.send_lock = threading.RLock()   # one request with changes at a time (deliver_share sends from other threads)
        self.emit_lock = threading.Lock()
        self.emit_ids = set()       # changes from the background the window has not been told yet
        self.emit_next = 0
        self.listeners = []
        self.status_listeners = []
        self.stranger = False                # the server does not know this account: everything stays here, see sign_in_again
        self.stranger_listeners = []
        self.read_again_at = None
        self.older_backup = False            # the server went back to an older backup: said once, see read_again
        self.asking, self.asked_at, self.tapped_at, self.signed_in_at, self.tries = threading.Lock(), None, None, None, 0
        self.unsaved_listeners = []          # the disk is full, or is not any more
        self.unsaved = False
        self.spare = None
        self.sealed_here = set()    # locked notes written here since the start
        self.channel_listeners = []
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.threads = []
        self.online = False
        self.api = None
        self.account = None
        self.identity = None
        self.share_keys = {}
        self.plain = {}
        self.seen_channels = set()
        self.save_timer = None
        self.files = FileStore(lambda: CACHE_DIR, memory_dir, lambda: self.account.private_key if self.account else None)
        self.state = self.load()

    # ========================================================
    # PERSISTENCE
    # ========================================================

    @staticmethod
    def read_state(path):
        """The state in [path]; None if there is no such file, ValueError if it is damaged."""
        try:
            with open(path, encoding="utf-8") as handle:
                state = json.load(handle)
        except FileNotFoundError:
            return None
        except (OSError, RecursionError) as error:
            raise ValueError(str(error)) from error
        base = empty_state()
        if not isinstance(state, dict) or any(
                key in state and not isinstance(state[key], type(base[key])) for key in ("remote", "pending", "users", "cursor", "spare")):
            raise ValueError("unexpected content")
        if not all(isinstance(entry, dict) for entry in [*state.get("remote", {}).values(), *state.get("pending", [])]):
            raise ValueError("unexpected entry")          # card f57be3f1
        base.update(state)
        return base

    def load(self):
        """Card a8302e6f: a damaged file was silently replaced by an empty state, and changes still waiting for the
        server were gone. Now it is kept aside and the previous version is used; the window says so."""
        damaged = False
        for path in (self.path, self.previous_path):
            try:
                state = self.read_state(path)
            except ValueError as error:
                print("LiNotes: Datei beschädigt:", path.name, error)
                damaged = True
                self.set_aside(path)
                continue
            if state is not None:
                if damaged:
                    self.load_problem = "previous"
                return state
        if damaged:
            self.load_problem = "lost"
        return empty_state()

    def set_aside(self, path):
        """Keep a damaged file under a name of its own, so the next save does not overwrite it."""
        target = path.with_name(f"{path.stem}.damaged-{time.strftime('%Y%m%d-%H%M%S')}-{new_id()[:4]}.json")
        try:
            os.replace(path, target)
        except OSError as error:
            print("LiNotes: Beschädigte Datei bleibt am Ort:", error)

    def forget_old_files(self):
        """After signing out or changing the account nothing of the old one stays behind."""
        for path in [self.previous_path, *DATA_DIR.glob("state-v2*.damaged-*.json")]:
            path.unlink(missing_ok=True)

    def forget_seen(self):
        from . import activity          # it needs DATA_DIR from here
        activity.forget_all()

    def seen_key(self):
        return self.account.private_key if self.account else None

    def save_soon(self):
        """Write local changes to disk shortly (also offline and without a server)."""
        with self.lock:
            if self.save_timer is not None:
                self.save_timer.cancel()
            self.save_timer = threading.Timer(0.4, self.save_or_tell)
            self.save_timer.start()

    def save_or_tell(self, wait=2):
        """Save; if the disk is full, say so and go on trying until it worked (card ee3831b2)."""
        try:
            self.save()
        except OSError as error:
            print("LiNotes: Sichern fehlgeschlagen:", error)
            self.set_unsaved(True)
            with self.lock:
                if self.save_timer is not None:
                    self.save_timer.cancel()
                self.save_timer = threading.Timer(wait, self.save_or_tell, (min(wait * 2, 60),))
                self.save_timer.daemon = True          # ending LiNotes does not wait for it
                self.save_timer.start()
            return False
        self.set_unsaved(False)
        return True

    def set_unsaved(self, unsaved):
        if unsaved != self.unsaved:
            self.unsaved = unsaved
            GLib.idle_add(lambda: ([callback() for callback in self.unsaved_listeners], False)[1])

    def unsent(self):
        """How many changes are only on this computer, or can be opened only here (keep_spare)."""
        with self.lock:
            return 0 if self.is_local else len({change["id"] for change in self.state["pending"]} | self.spares().keys())

    def save(self):
        """Write the state file. Under the lock only a shallow copy is taken (remote objects and pending
        changes are replaced as a whole, never changed inside); the JSON is then written object by
        object outside the lock, so the window keeps working meanwhile – one big json.dumps held the
        lock and the interpreter for a third of a second after every edit (card b9046682)."""
        with self.save_lock:
            with self.lock:
                snapshot = {key: (dict(value) if key == "remote" else list(value) if key == "pending" else copy.deepcopy(value))
                            for key, value in self.state.items()}
            temp = self.path.with_name(f"state.{threading.get_ident()}.tmp")
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "w") as handle:
                    handle.write("{")
                    for index, (key, value) in enumerate(snapshot.items()):
                        handle.write(("," if index else "") + json.dumps(key) + ":")
                        if key == "remote":
                            handle.write("{")
                            for number, (object_id, stored) in enumerate(value.items()):
                                handle.write(("," if number else "") + json.dumps(object_id) + ":" + json.dumps(stored, ensure_ascii=False))
                            handle.write("}")
                        elif key == "pending":
                            handle.write("[" + ",".join(json.dumps(change, ensure_ascii=False) for change in value) + "]")
                        else:
                            handle.write(json.dumps(value, ensure_ascii=False))
                    handle.write("}")
                    # On disk before it takes the old file's place – otherwise a power cut leaves an empty file (card a8302e6f).
                    handle.flush()
                    os.fsync(handle.fileno())
            except BaseException:
                temp.unlink(missing_ok=True)   # e.g. disk full: no half files left behind
                raise
            # The version so far stays as the previous one. A link, so that there is a state file at every moment.
            link = self.path.with_name(f"state.{threading.get_ident()}.old")
            try:
                link.unlink(missing_ok=True)
                os.link(self.path, link)
                os.replace(link, self.previous_path)
            except FileNotFoundError:
                pass   # first save
            except OSError as error:
                print("LiNotes: Vorige Fassung nicht gesichert:", error)
            os.replace(temp, self.path)

    # ========================================================
    # ACCOUNT
    # ========================================================

    @property
    def user(self):
        return self.state.get("user")

    @property
    def username(self):
        return (self.user or {}).get("username") or ""

    @property
    def user_id(self):
        return self.user["id"] if self.user else None

    @property
    def server(self):
        return self.state.get("server")

    def restore(self):
        user = self.user
        if not user:
            if self.load_problem is None:          # signed out with an earlier version, which left the files there
                self.forget_seen()
                if self.state != empty_state():          # the server, and what a late answer brought back: names, notes (72d425ec)
                    self.state = empty_state()
                    self.save()
                    self.previous_path.unlink(missing_ok=True)
                threading.Thread(target=self.files.forget_all, daemon=True).start()
            return False
        token, secret = load_credentials(self.server, user["username"])
        if not secret or (self.server and not token):
            return False
        self.api = Api(self.server, token) if self.server else None
        self.account = e2e.Account(secret)
        self.unlock_identity()
        self.rebuild()
        from . import activity          # it needs DATA_DIR from here
        activity.forget_text(self.seen_key(), lambda note_id: bool((self.get(note_id) or {"data": {"enc": 1}})["data"].get("enc")))
        threading.Thread(target=self.files.move_old, args=(self.stopping.is_set,), daemon=True).start()
        return True

    def unlock_identity(self):
        sealed = self.state.get("identity")
        if sealed:
            self.identity = e2e.Identity.from_sealed(self.account, sealed)

    def sign_in(self, server, response, account, save=True):
        """Store a fresh session (after register, login, link or key file)."""
        server = server.rstrip("/")
        with self.lock:
            same = (self.state.get("server") == server and self.user and self.user["id"] == response["user"]["id"])
            if not same:
                self.state = empty_state(server)
            self.state["server"] = server
            self.state["user"] = response["user"]
            self.state["users"] = response.get("users", [])
            self.state["identity"] = response["identity"]
        store_credentials(server, response["user"]["username"], response["token"], account.secret)
        self.api = Api(server, response["token"])
        self.account = account
        self.unlock_identity()
        self.rebuild()
        if not save:
            return
        self.save()
        if not same:
            self.previous_path.unlink(missing_ok=True)
            self.forget_seen()
            self.files.forget_all()

    # ========================================================
    # WITHOUT A SERVER (everything stays on this computer)
    # ========================================================

    @property
    def is_local(self):
        return bool(self.user) and not self.server

    def start_local(self, name):
        account = e2e.Account.create()
        identity = e2e.Identity()
        with self.lock:
            self.state = empty_state("")
            self.state["user"] = {"id": LOCAL_USER, "username": "", "name": name or _("Ich"), "identity": identity.public}
            self.state["users"] = [self.state["user"]]
            self.state["identity"] = identity.export_sealed(account)
        store_credentials("", "", "", account.secret)
        self.api = None
        self.account = account
        self.unlock_identity()
        self.rebuild()
        self.save()

    def connect_local(self, server, response, account):
        """Move everything made without a server into a server account (new,
        or existing via linking / key file). Blocking. Raises VaultConflict
        before changing anything if both have a notes password.
        Card 8c843b1c: everything that needs the network comes first. The switch itself is one step, saved once – if
        anything fails before, this computer goes on without a server and nothing is lost."""
        old_account = self.account
        uid = response["user"]["id"]
        temp = Api(server.rstrip("/"), response["token"])
        local = self.objects()
        has_vault = any(o["kind"] == "vault" for o in local) and any(o["kind"] == "note" and o["data"].get("enc") for o in local)
        if has_vault:
            try:
                temp.get_object(f"vault-{uid}")
                raise VaultConflict()
            except ApiError as error:
                if error.status != 404:
                    raise   # not reachable is not "there is none"
        answers, more = [], True
        while more:
            answers.append(temp.pull(answers[-1]["cursor"] if answers else 0))
            more = answers[-1].get("more")
        mapping, moved = {}, []
        if LOCAL_FILES.exists():
            for path in LOCAL_FILES.iterdir():
                content = e2e.open_bytes(old_account.private_key, path.read_bytes(), path.name)
                file_id = temp.upload(e2e.seal_bytes(account.private_key, content, path.name), None)
                mapping[f"local:{path.name}"] = f"{file_id}:{path.name}"
                moved.append(path)
        containers = {"folder", "list", "board", "column", "settings", "contacts", "vault"}
        with self.lock:
            before = {name: getattr(self, name) for name in ("state", "api", "account", "identity", "share_keys", "plain")}
            local = [copy.deepcopy(obj) for obj in self.plain.values() if not obj["deleted"]]
            try:
                for obj in local:
                    mapping[obj["id"]] = remap_id(obj["id"], uid)
                self.sign_in(server, response, account, save=False)
                for answer in answers:
                    self.take_answer(answer)
                for obj in local:
                    new = mapping[obj["id"]]
                    # An existing account keeps its own default folder, list and board.
                    if new != obj["id"] and obj["kind"] in containers and self.get(new):
                        continue
                    self.put(obj["kind"], remap_data(obj["data"], mapping, uid), None, new, notify=False)
                self.save()
            except Exception:
                for name, value in before.items():
                    setattr(self, name, value)
                raise
        self.previous_path.unlink(missing_ok=True)
        clear_credentials("", "")
        for path in moved:
            path.unlink(missing_ok=True)
        self.files.forget_all()          # encrypted for the account there was; everything is on the server now
        self.emit_from_thread(set(self.plain))

    def sign_out(self):
        self.stop()
        try:
            if self.api:
                self.api.logout()
        except ApiError:
            pass
        if self.user:
            clear_credentials(self.server, self.user["username"])
        self.set_stranger(False)
        self.forget_spare()
        self.sealed_here.clear()
        if LOCAL_FILES.exists():
            for path in LOCAL_FILES.iterdir():
                path.unlink()
        with self.lock:          # an answer still on its way belongs to the state there was (72d425ec), see pull_once
            self.state = empty_state()          # not the server either: it tells where the account is
            self.fallen.clear()
            self.api = self.account = self.identity = None
            self.plain = {}
            self.share_keys = {}
        self.save()
        self.forget_old_files()
        self.forget_seen()
        self.files.forget_all()

    def users(self):
        return self.state["users"]

    def user_name(self, user_id):
        for user in self.state["users"]:
            if user["id"] == user_id:
                return user["name"]
        return "?"

    def user_by_id(self, user_id):
        return next((user for user in self.state["users"] if user["id"] == user_id), None)

    # ========================================================
    # ENCRYPTION
    # ========================================================

    def key_for(self, share):
        if share is None:
            return self.account.private_key
        return self.share_keys.get(share)

    def encrypt(self, obj):
        """Plain object -> server data."""
        data = obj["data"]
        object_id = obj["id"]
        if obj["kind"] == "share":
            key = self.share_keys[object_id]
            return {"v": 2, "keys": data.get("keys", {}),
                    "m": e2e.seal(key, {k: v for k, v in data.items() if k != "keys"}, f"{object_id}|m")}
        key = self.key_for(obj.get("share"))
        if obj["kind"] == "note":
            body = {k: data[k] for k in ("body", "enc") if k in data}
            meta = {k: v for k, v in data.items() if k not in ("body", "enc")}
            if "body" in data:
                # Title and first line stay readable (for us) when a phone only
                # keeps the note's metadata – see "Auf dem Gerät behalten".
                lines = [b.get("x", "").strip() for b in data["body"] if b.get("x", "").strip()]
                meta["title"] = lines[0][:120] if lines else ""
                meta["preview"] = " ".join(lines[1:])[:160]
            else:
                # Locked notes keep their title visible (like Apple's Notes) – it stays
                # end-to-end encrypted like all metadata; the preview would leak content.
                if "enc" not in data:
                    meta.pop("title", None)
                meta.pop("preview", None)
            return {"v": 2, "m": e2e.seal(key, meta, f"{object_id}|m"), "b": e2e.seal(key, body, f"{object_id}|b")}
        return {"v": 2, "m": e2e.seal(key, data, f"{object_id}|m")}

    def decrypt(self, remote):
        """Server object -> plain object (None if we lack the key or it cannot be read: the other notes open all the same,
        card 4d037c81)."""
        obj = {key: remote[key] for key in ("id", "kind", "share", "owner", "deleted", "version", "updated", "updated_by")}
        obj["space"] = "shared" if remote.get("share") else "private"
        if remote.get("deleted"):
            obj["data"] = {}
            return obj
        try:
            data = fields(remote.get("data") or {})
            if remote["kind"] == "share":
                wrapped = data.get("keys", {}).get(str(self.user_id))
                if wrapped is None:
                    return None
                key = e2e.unwrap_key(self.identity, wrapped, remote["id"])
                self.share_keys[remote["id"]] = key
                plain = fields(e2e.open_sealed(key, data["m"], f"{remote['id']}|m")) if "m" in data else {}
                plain["keys"] = data.get("keys", {})
                return self.as_shown(obj, plain)
            key = self.key_for(remote.get("share"))
            if key is None:
                return None
            plain = fields(e2e.open_sealed(key, data["m"], f"{remote['id']}|m"))
            if "b" in data:
                plain.update(fields(e2e.open_sealed(key, data["b"], f"{remote['id']}|b")))
            return self.as_shown(obj, plain)
        except Exception as error:          # any: one object must never keep the others from opening (as on Android)
            print("LiNotes: Objekt nicht lesbar:", remote.get("id"), type(error).__name__, error)
            return None

    @staticmethod
    def as_shown(obj, plain):
        obj["data"] = shape.shown(obj["kind"], plain)
        if obj["data"] is not plain:
            print("LiNotes: Falsche Werte weggelassen:", obj["id"], obj["kind"])
        return obj

    def rebuild(self, changed=None):
        """Decrypt the local copy of all server objects (shares first). [changed]: only these objects – every change by
        anybody decrypted everything, and the window waited for the lock meanwhile (card 32d99168). A changed share
        may open or close other objects, so then everything is done."""
        with self.lock:
            if changed is not None and self.rebuild_only(changed):
                return
            self.plain = {}
            self.share_keys = {}
            remote = self.state["remote"]
            ordered = sorted(remote.values(), key=lambda item: item["kind"] != "share")
            for item in ordered:
                plain = self.decrypt(item)
                if plain is not None:
                    self.plain[item["id"]] = plain
            # Local edits not yet on the server win (they are stored
            # encrypted too, so decrypt them the same way).
            pending = sorted(self.state["pending"], key=lambda change: change["kind"] != "share")
            for change in pending:
                plain = self.decrypt(self.pending_as_remote(change))
                if plain is not None:
                    self.plain[change["id"]] = plain

    def rebuild_only(self, changed):
        remote = self.state["remote"]
        pending = {change["id"]: change for change in self.state["pending"]}
        for object_id in changed:
            known = remote.get(object_id) or pending.get(object_id) or self.plain.get(object_id)
            if known is not None and known["kind"] == "share" or object_id in self.share_keys:
                return False
        for object_id in changed:
            # Local edits not yet on the server win, as in rebuild().
            stored = self.pending_as_remote(pending[object_id]) if object_id in pending else remote.get(object_id)
            plain = self.decrypt(stored) if stored is not None else None
            if plain is None and object_id in pending and object_id in remote:
                plain = self.decrypt(remote[object_id])
            if plain is not None:
                self.plain[object_id] = plain
            else:
                self.plain.pop(object_id, None)
        return True

    def pending_as_remote(self, change):
        existing = self.state["remote"].get(change["id"])
        return {
            "id": change["id"], "kind": change["kind"], "share": change.get("share"),
            "owner": existing["owner"] if existing else self.user_id,
            "data": change["data"], "deleted": change["deleted"], "version": change.get("base", 0),
            "updated": change.get("updated", time.time()), "updated_by": self.user_id,
        }

    # ========================================================
    # LOCAL OBJECTS
    # ========================================================

    def objects(self, kind=None, include_deleted=False):
        with self.lock:
            return [
                obj for obj in self.plain.values()
                if (kind is None or obj["kind"] == kind) and (include_deleted or not obj.get("deleted"))
            ]

    def get(self, object_id):
        with self.lock:
            obj = self.plain.get(object_id)
            return obj if obj and not obj.get("deleted") else None

    def known(self, object_id):
        """Whether the id is taken, also by something deleted."""
        with self.lock:
            return object_id in self.plain or object_id in self.state["remote"] or any(change["id"] == object_id for change in self.state["pending"])

    def put(self, kind, data, share=None, object_id=None, notify=True, members=None):
        """Create or update an object locally, encrypt it and queue it."""
        with self.lock:
            object_id = object_id or new_id()
            existing = self.plain.get(object_id)
            obj = {
                "id": object_id, "kind": kind, "share": share,
                "space": "shared" if share else "private",
                "owner": existing["owner"] if existing else self.user_id,
                "data": copy.deepcopy(data), "deleted": False,
                "version": existing.get("version", 0) if existing else 0,
                "updated": time.time(), "updated_by": self.user_id,
            }
            self.plain[object_id] = obj
            if kind == "note" and data.get("enc"):
                self.sealed_here.add(object_id)
            self.queue(obj, members)
        if notify:
            self.emit({object_id})
        return obj

    def spare_key(self, make=False):
        """Opens nothing but what [keep_spare] put aside. Without a keyring only as long as LiNotes runs."""
        place = (self.state.get("server") or "", self.username)
        if self.spare is None:
            try:
                self.spare = load_spare_key(*place)
            except Exception:
                pass
        if self.spare is None and make:
            self.spare = os.urandom(32)
            try:
                store_spare_key(*place, self.spare)
            except Exception as error:
                print("LiNotes: Schlüssel nicht im Schlüsselbund:", error, file=sys.stderr)
        return self.spare

    def spares(self):
        """What was put aside and still counts: the note is here as it was then. Under the lock."""
        return {object_id: one for object_id, one in self.state["spare"].items()
                if (note := self.get(object_id)) and (note["data"].get("enc") or {}).get("n") == one["of"]}

    def keep_spare(self, key):
        """Another device changed the notes password (2ab6d7bd). If that was an older LiNotes, nothing opens any more what was typed here with
        the key from before. So that is put aside, and only that: sealed with a key made for it, until the new password is entered here. The key
        from before is not kept, it might open more than what was written here.
        Without „frueher“ it was an older LiNotes: then every note the key from before still opens, the other device may not have known it. What it
        seals anew and sends falls out by itself, see [spares]."""
        with self.lock:
            spare = self.spares()
            handed_on = ((self.get(f"vault-{self.user_id}") or {}).get("data") or {}).get("frueher")
            for object_id in ({change["id"] for change in self.state["pending"]} | self.sealed_here if handed_on
                              else {note["id"] for note in self.objects("note")}):
                note = self.get(object_id)
                box = note and note["kind"] == "note" and note["owner"] == self.user_id and note["data"].get("enc")
                if not box or spare.get(object_id, {}).get("of") == box["n"]:
                    continue
                try:
                    content = vault.open_box(key, box)
                except Exception:
                    continue
                spare[object_id] = {"of": box["n"], "enc": vault.seal(self.spare_key(make=True), content)}
            changed = spare != self.state["spare"]
            self.state["spare"] = spare
        if changed:
            self.save_soon()

    def forget_spare(self):
        self.spare = None
        try:
            clear_spare_key(self.state.get("server") or "", self.username)
        except Exception:
            pass

    def seal_anew(self, key):
        """The notes password of now was entered: what was put aside gets the new one, unless that opens it already. Then nothing is aside any more."""
        with self.lock:
            if not self.state["spare"]:
                return
            changed, left = set(), {}
            data = (self.get(f"vault-{self.user_id}") or {}).get("data")
            for object_id, one in self.spares().items():
                note = self.get(object_id)
                try:
                    vault.open_any(key, note["data"]["enc"], data)
                    continue
                except Exception:
                    pass
                try:
                    content = vault.open_box(self.spare_key(), one["enc"])
                except Exception:
                    left[object_id] = one
                    continue
                self.put("note", dict(note["data"], enc=vault.seal(key, content)), note.get("share"), object_id, notify=False)
                changed.add(object_id)
            self.state["spare"] = left
        if changed:
            self.emit_from_thread(changed)
        try:
            self.save()
        except OSError:  # no room: the key is kept for the next time
            return
        if not left:
            self.forget_spare()

    def change_vault(self, old, new, hint=""):
        """A new notes password (21bc1cb8): first every locked note is opened and sealed anew, then the password and all of them go in line in
        one step, the password first. → (new key, how many); if one cannot be opened nothing changes, and LockedDamaged names it.
        What my other devices wrote has to be here: two new passwords at once would leave notes that only the lost one opens.
        Call it off the main thread. Twin of changeVault in SyncEngine.kt."""
        if self.api is not None:
            self.push_once()
            self.pull_once()
        data, new_key = vault.create_vault(new, hint or "")
        with self.lock:
            existing = self.get(f"vault-{self.user_id}")
            old_key = vault.unlock(existing["data"], old)
            self.seal_anew(old_key)
            vault.keep_former(data, new_key, ([old_key] + vault.former(existing["data"], old_key))[:10])
            ready = []
            for note in self.objects("note"):
                if note["data"].get("enc") and note["owner"] == self.user_id:
                    try:
                        content = vault.open_any(old_key, note["data"]["enc"], existing["data"])
                    except Exception as error:
                        raise LockedDamaged(note) from error
                    ready.append((note, dict(note["data"], enc=vault.seal(new_key, content))))
            self.put("vault", data, None, existing["id"], notify=False)
            for note, sealed in ready:
                self.put("note", sealed, note.get("share"), note["id"], notify=False)
            self.sealed_here.clear()
        self.emit_from_thread({existing["id"], *(note["id"] for note, _sealed in ready)})
        return new_key, len(ready)

    def update(self, object_id, notify=True, **fields):
        obj = self.get(object_id)
        if obj is None:
            return None
        data = dict(obj["data"])
        data.update(fields)
        return self.put(obj["kind"], data, obj.get("share"), object_id, notify)

    def delete(self, object_id, notify=True):
        with self.lock:
            obj = self.plain.get(object_id)
            if obj is None:
                return
            obj = dict(obj, deleted=True, data={})
            self.plain[object_id] = obj
            self.queue(obj)
            if obj["kind"] == "note" and len(kept := marks.deleted(self.marks(), object_id)) != len(self.marks()):
                self.set_marks(kept)
        if notify:
            self.emit({object_id})

    def queue(self, obj, members=None):
        change = {
            "id": obj["id"], "kind": obj["kind"], "share": obj.get("share"),
            "data": {} if obj["deleted"] else self.encrypt(obj),
            "deleted": obj["deleted"], "base": obj.get("version", 0), "updated": obj["updated"],
        }
        if obj["kind"] == "share":
            change["members"] = members if members is not None else [
                int(uid) for uid in obj["data"].get("keys", {}) if int(uid) != self.user_id
            ]
        known = self.state["remote"].get(obj["id"])
        if known is not None and not known["deleted"]:
            # What this change started from: tells later which fields were really changed here.
            change["ancestor"] = {"data": known["data"], "share": known.get("share")}
        pending = self.state["pending"]
        for index, existing in enumerate(pending):
            if existing["id"] == obj["id"]:
                change["base"] = existing["base"]
                change["ancestor"] = existing.get("ancestor")
                change["sent"] = existing.get("sent")
                # Move to the end: a new share must reach the server before
                # the objects that were just moved into it.
                del pending[index]
                break
        pending.append(change)
        self.wake.set()
        self.save_soon()

    # ========================================================
    # SHARES
    # ========================================================

    def container_members(self, obj):
        """Objects that move together with `obj` into or out of a share.
        A folder takes everything inside along (like Apple's shared folders):
        subfolders, their notes, lists with their items, boards with columns and cards."""
        kind = obj["kind"]
        result = [obj]
        if kind == "folder":
            tree, todo = {obj["id"]}, [obj["id"]]
            folders = self.objects("folder")
            while todo:
                parent = todo.pop()
                for folder in folders:
                    if folder["data"].get("parent") == parent and folder["id"] not in tree:
                        tree.add(folder["id"])
                        todo.append(folder["id"])
                        result.append(folder)
            result += [n for n in self.objects("note") if n["data"].get("folder") in tree]
            for container in self.objects("list") + self.objects("board") + self.objects("plan"):
                if container["data"].get("folder") in tree:
                    result += self.container_members(container)
        elif kind == "list":
            result += [i for i in self.objects("item") if i["data"].get("list") == obj["id"]]
        elif kind == "board":
            result += [c for c in self.objects("column") + self.objects("card") if c["data"].get("board") == obj["id"]]
        return result

    def share_for(self, item, share):
        """The share an object really goes into: a locked note stays private, even in a shared folder (card d614aaa6) –
        others could read its title, and its password belongs to one person only."""
        return None if item["kind"] == "note" and item["data"].get("enc") else share

    def locked_inside(self, object_id):
        """How many of my locked notes are inside (they stay private when this is shared)."""
        obj = self.get(object_id)
        return sum(1 for item in self.container_members(obj) if item["id"] != object_id and item["owner"] == self.user_id
                   and item["kind"] == "note" and item["data"].get("enc")) if obj else 0

    def withdraw_locked(self):
        """Locked notes that earlier versions shared along with their folder come back out of the share."""
        found = [note for note in self.objects("note") if note.get("share") and note["owner"] == self.user_id and note["data"].get("enc")]
        for note in found:
            self.put("note", note["data"], None, note["id"], notify=False)
        return found

    def share_after_move(self, obj, folder_id):
        field = "parent" if obj["kind"] == "folder" else "folder"
        target = self.get(folder_id) if folder_id else None
        old_place = self.get(obj["data"].get(field) or "")
        if target is not None and target.get("share"):
            return target["share"]
        if not obj.get("share") or self.shared_on_its_own(obj):
            return obj.get("share")
        made = self.get(obj["share"])
        if (old_place is not None and old_place.get("share") == obj["share"]) or (made is not None and made["data"].get("target")):
            return None  # it was shared through its old folder, which may be gone by now
        return obj["share"]

    def shared_on_its_own(self, obj):
        """The share was made for this object, not for a folder around it."""
        share = self.get(obj["share"]) if obj.get("share") else None
        return share is not None and share["data"].get("target") == obj["id"]

    def someone_loses(self, item, members):
        return (item["owner"] == self.user_id and self.shared_on_its_own(item)
                and bool(set(self.share_members(item["share"])) - {self.user_id} - set(members)))

    def loses_by_moving(self, object_id, folder_id):
        """Would someone I shared this with on its own no longer see it in that folder (b12a85f8)?"""
        obj = self.get(object_id)
        share = self.share_after_move(obj, folder_id)
        return share != obj.get("share") and self.someone_loses(obj, self.share_members(share))

    def loses_inside(self, obj, members):
        return any(item["id"] != obj["id"] and self.someone_loses(item, members) for item in self.container_members(obj))

    def loses_inside_by_moving(self, object_id, folder_id):
        """The same for what lies in a folder that goes into another one."""
        obj = self.get(object_id)
        share = self.share_after_move(obj, folder_id)
        return share != obj.get("share") and self.loses_inside(obj, self.share_members(share))

    def loses_inside_by_sharing(self, object_id, members):
        """The same when a folder is shared with exactly `members`. Only adding people moves nothing, see set_sharing."""
        obj = self.get(object_id)
        if self.shared_on_its_own(obj) and set(self.share_members(obj["share"])) - {self.user_id} <= set(members):
            return False
        return self.loses_inside(obj, members)

    def restore_note(self, note_id):
        """Out of the trash again. Is its folder gone, it goes into my own one and out of that folder's share, with its files
        (a764007c). Returns the name of that folder then. Over the network, so not from the window's thread."""
        note = self.get(note_id)
        if note is None:
            return None
        home = None if self.get(note["data"].get("folder") or "") else model.default_private_folder(self.user_id)
        # Someone else's cannot leave its share: the server lets only its owner do that.
        share = self.share_after_move(note, home) if home and note["owner"] == self.user_id else note.get("share")
        self.change_share([(note_id, share)], {note_id: {"folder": home}} if home else None, without=("trashed",))
        self.emit_from_thread({note_id})
        return ((self.get(home) or {"data": {}})["data"].get("name") or _("Notizen")) if home else None

    def move_to_folder(self, object_id, folder_id):
        """Move a folder (field "parent"), list or board (field "folder") into a folder
        (None = top / no folder). Into a shared folder it takes on the folder's share
        with everything inside (re-encrypted); out of it, it becomes private again –
        unless it was shared on its own. Blocking (pictures are uploaded again)."""
        obj = self.get(object_id)
        if obj is None:
            return
        field = "parent" if obj["kind"] == "folder" else "folder"
        share = self.share_after_move(obj, folder_id)
        # Runs in a worker thread: the window is told on the main loop (GTK is not thread-safe).
        if share == obj.get("share"):
            self.update(object_id, notify=False, **{field: folder_id})
            self.emit_from_thread({object_id})
            return
        self.change_share([(item["id"], self.share_for(item, share)) for item in self.container_members(obj)],
                          {object_id: {field: folder_id}})
        self.emit_from_thread({object_id})

    def share_members(self, share_id):
        share = self.get(share_id) if share_id else None
        if share is None:
            return []
        return sorted(int(uid) for uid in share["data"].get("keys", {}))

    def set_sharing(self, object_id, member_ids):
        """Share a container (or single note) with exactly `member_ids`
        (besides the owner). An empty list makes it private again.
        Removing someone always rotates the key (card 5939587a: „Privatsphäre
        first“): own objects move at once; other people's stay readable in the old
        share for those who remain until their owners move them (follow_moved_shares)."""
        obj = self.get(object_id)
        if obj is None:
            return
        # Card 67a81d2c: only the owner can share. Anyone else only created an empty share of their own (nothing of the
        # owner's may move) and was told „geteilt“ – the new person still saw nothing.
        if obj["owner"] != self.user_id:
            raise ValueError(_("Nur {name} kann das teilen.", name=self.user_name(obj["owner"])))
        member_ids = sorted(set(member_ids) - {self.user_id})
        current = obj.get("share")
        current_members = [uid for uid in self.share_members(current) if uid != self.user_id]
        if current and set(member_ids) == set(current_members):
            return current
        if member_ids and obj["kind"] == "note" and obj["data"].get("enc"):
            raise ValueError(_("Gesperrte Notizen können nicht geteilt werden."))
        self.withdraw_locked()   # before anyone new gets the key (card d614aaa6)
        old = self.get(current) if current else None
        own_share = old is not None and old["owner"] == self.user_id and old["data"].get("target") == object_id
        foreign = [item for item in self.container_members(obj) if item["owner"] != self.user_id]
        # Card fc38cfad (lost cards twice on 08.10.): the server lets only an object's owner move it to another share, so
        # other people's cards stayed behind in the old share – whose keys were then emptied. Adding people keeps the
        # share and wraps its key for them.
        if own_share and set(current_members) <= set(member_ids):
            self.rewrap_share(current, member_ids)
            self.emit_from_thread({object_id})
            return current

        new_share = None
        if member_ids:
            new_share = "share-" + new_id()
            key = e2e.new_key()
            self.share_keys[new_share] = key
            keys = {}
            for uid in [self.user_id] + member_ids:
                user = self.user_by_id(uid)
                if user is None or not user.get("identity"):
                    raise ValueError(_("Unbekannter Account {uid}", uid=uid))
                keys[str(uid)] = e2e.wrap_key(key, user["identity"], new_share)
            self.put("share", {"keys": keys, "target": object_id, "name": obj["data"].get("name") or obj["kind"]},
                     new_share, new_share, notify=False, members=member_ids)

        # Re-encrypt the container and its content with the new key
        # (attachments are uploaded again, encrypted with the new key).
        # The server would refuse other people's; they stay readable in the share they are in (card fc38cfad).
        try:
            self.change_share([(item["id"], self.share_for(item, new_share)) for item in self.container_members(obj)
                               if item["owner"] == self.user_id])
        except Exception:
            if new_share:   # nothing has moved into it: nobody keeps a key to it
                self.put("share", dict(self.get(new_share)["data"], keys={}), new_share, new_share, notify=False, members=[])
            raise
        # The old share is emptied only when it was this object's own and nothing of anyone else is left in it – a
        # folder's share stays for the folder (card fc38cfad). With others' objects inside it keeps only those who stay
        # and points to the new share: their owners move them there on their next sync (card 5939587a).
        if current and current != new_share and own_share:
            if foreign:
                stay = {str(uid) for uid in [self.user_id] + member_ids}
                keys = {uid: wrapped for uid, wrapped in old["data"].get("keys", {}).items() if uid in stay}
                self.put("share", dict(old["data"], keys=keys, moved_to=new_share), current, current, notify=False, members=member_ids)
            else:
                self.put("share", dict(old["data"], keys={}), current, current, notify=False, members=[])
        # Called from a worker thread (run_async): tell the window on the main loop.
        self.emit_from_thread({object_id})
        return new_share

    def follow_moved_shares(self):
        """Someone was removed from a share holding my objects (card 5939587a): the share now points to its successor –
        I move mine there, re-encrypted with its key. The share's owner empties it once nothing is left inside."""
        moves = []
        with self.lock:
            for share in [o for o in self.plain.values() if o["kind"] == "share" and not o["deleted"]]:
                target = share["data"].get("moved_to")
                if not target or target not in self.share_keys:
                    continue
                inside = [o for o in self.plain.values() if o.get("share") == share["id"] and o["kind"] != "share" and not o["deleted"]]
                mine = [o for o in inside if o["owner"] == self.user_id]
                moves.append((share, target, mine, len(inside) - len(mine)))
        withdrawn = self.withdraw_locked()
        moved = False
        for share, target, mine, others in moves:
            for item in mine:
                if self.share_for(item, target) is None:
                    continue   # just withdrawn
                if self.follow(item["id"], target):
                    moved = True
                else:
                    others += 1   # still inside: the old share stays until it has moved, too
            if share["owner"] == self.user_id and not others and share["data"].get("keys"):
                self.put("share", dict(share["data"], keys={}), share["id"], share["id"], notify=False, members=[])
        followed = self.follow_container_shares()
        return moved or followed or bool(withdrawn)

    # Which field points from a member to the container whose share it belongs to.
    CONTAINER_FIELD = {"card": "board", "column": "board", "item": "list"}

    def follow_container_shares(self):
        """Card 67a81d2c (20.10.2026, LiLaunch board): a board in a shared folder was shared on its own with one more
        person. It got a new share; the cards of other people stayed in the folder's share – that one keeps its
        target and gets no moved_to – so the new person saw only the board owner's cards. Rule: my cards, columns and
        list items follow the share of their board/list when I hold its key."""
        moves = []
        with self.lock:
            for item in self.plain.values():
                field = self.CONTAINER_FIELD.get(item["kind"])
                if not field or item["deleted"] or item["owner"] != self.user_id:
                    continue
                container = self.plain.get(item["data"].get(field) or "")
                if container is None or container["deleted"]:
                    continue
                target = container.get("share")
                if target and target != item.get("share") and target in self.share_keys:
                    moves.append((item, target))
        return any([self.follow(item["id"], target) for item, target in moves])

    def follow(self, object_id, target):
        """Moves an own object after its share. If its pictures cannot be transferred now, it stays for the next sync."""
        try:
            self.change_share([(object_id, target)])
            return True
        except (ApiError, OSError) as error:
            print("LiNotes: Umzug in eine andere Freigabe wartet:", repr(error))
            return False

    def rewrap_share(self, share_id, member_ids):
        """The share's key, wrapped for exactly the owner and `member_ids`: those who stay keep their entry, new
        ones get the same key – nothing is re-encrypted, nobody's objects move (card fc38cfad)."""
        old = self.get(share_id)
        key = self.share_keys[share_id]
        keys = {}
        for uid in [self.user_id] + member_ids:
            wrapped = old["data"].get("keys", {}).get(str(uid))
            if wrapped is None:
                user = self.user_by_id(uid)
                if user is None or not user.get("identity"):
                    raise ValueError(_("Unbekannter Account {uid}", uid=uid))
                wrapped = e2e.wrap_key(key, user["identity"], share_id)
            keys[str(uid)] = wrapped
        self.put("share", dict(old["data"], keys=keys), share_id, share_id, notify=False, members=member_ids)

    # Pictures, attached files and link-preview pictures are encrypted with the share's key.
    @staticmethod
    def file_blocks(data):
        return [block for block in data.get("body") or [] if block.get("t") in ("image", "file", "link") and block.get("f")]

    def rekey_file(self, reference, share, new_share):
        """The reference of the same file for another share. Raises if it cannot be transferred now; a file that is lost
        or cannot be read anyway keeps its reference and holds nothing up."""
        try:
            if share is not None and self.key_for(share) is None:
                raise e2e.CryptoError("no key")
            content = self.fetch_file(reference, share).read_bytes()
        except (e2e.CryptoError, FileNotFoundError) as error:
            print("LiNotes: Datei ist nicht lesbar:", repr(error))
            return reference
        except ApiError as error:
            if error.status != 404:
                raise
            print("LiNotes: Datei fehlt auf dem Server:", repr(error))
            return reference
        return self.upload_file(content, new_share)

    def rekey_files(self, item, new_share):
        data = copy.deepcopy(item["data"])
        for block in self.file_blocks(data):
            block["f"] = self.rekey_file(block["f"], item.get("share"), new_share)
        return data

    def repair_files(self):
        """Once per computer: pictures and files that earlier versions left behind when something was shared are still
        encrypted for the place they were in, and nobody but me can open them. They are transferred now (card 8c843b1c)."""
        if self.state.get("files_checked") or not self.api:
            return
        try:
            with self.lock:
                mine = [o["id"] for o in self.plain.values() if o["owner"] == self.user_id and o.get("share") in self.share_keys
                        and not o["deleted"] and self.file_blocks(o["data"])]
            for object_id in mine:
                obj = self.get(object_id)
                if obj is None or obj["deleted"] or obj.get("share") not in self.share_keys:
                    continue
                share, better = obj["share"], {}
                for block in self.file_blocks(obj["data"]):
                    if self.stopping.is_set():
                        return
                    content = self.left_behind(block["f"], share)
                    if content is not None:
                        better[block["f"]] = self.upload_file(content, share)
                with self.lock:
                    now = self.get(object_id)
                    if better and now is not None and not now["deleted"] and now.get("share") == share:
                        data = copy.deepcopy(now["data"])
                        for block in self.file_blocks(data):
                            block["f"] = better.get(block["f"], block["f"])
                        self.put(now["kind"], data, share, object_id, notify=False)
                if better:
                    self.emit_from_thread({object_id})
            self.state["files_checked"] = True
            self.save_soon()
        except (ApiError, OSError) as error:
            print("LiNotes: Bilder werden beim nächsten Start weiter geprüft:", repr(error))

    def left_behind(self, reference, share):
        """The content, if the file is not encrypted for this share but for another place of mine."""
        file_id, _sep, name = reference.partition(":")
        if file_id == "local":
            return None
        try:
            blob = self.api.download(file_id)
        except ApiError as error:
            if error.status == 404:
                return None
            raise
        for key in [self.share_keys[share], self.account.private_key] + list(self.share_keys.values()):
            try:
                content = e2e.open_bytes(key, blob, name or file_id)
            except e2e.CryptoError:
                continue
            return None if key == self.share_keys[share] else content
        return None

    def change_share(self, places, fields=None, without=()):
        """Move objects into other shares: [(id, share)], [fields] = {id: changed fields}, `without`: fields that go.
        First every file is transferred, then all objects move in one step – if a file fails, nothing has moved. What is
        written meanwhile is kept. Over the network, so not from the window's thread."""
        done = {}
        while True:
            with self.lock:
                items = [(self.get(object_id), share) for object_id, share in places]
                items = [(item, share) for item, share in items if item is not None and not item["deleted"]]
                missing = [(block["f"], item.get("share"), share) for item, share in items if item.get("share") != share
                           for block in self.file_blocks(item["data"]) if (block["f"], share) not in done]
                if not missing:
                    for item, share in items:
                        data = copy.deepcopy(item["data"])
                        if item.get("share") != share:
                            for block in self.file_blocks(data):
                                block["f"] = done[(block["f"], share)]
                        data.update((fields or {}).get(item["id"], {}))
                        for field in without:
                            data.pop(field, None)
                        self.put(item["kind"], data, share, item["id"], notify=False)
                    return
            for reference, old, new in missing:
                if (reference, new) not in done:
                    done[(reference, new)] = self.rekey_file(reference, old, new)

    # ========================================================
    # KEY FILE – recommended, never forced (first start stays simple)
    # ========================================================

    def settings(self):
        obj = self.get(f"settings-{self.user_id}")
        return dict(obj["data"]) if obj else {}

    def update_settings(self, **fields):
        data = self.settings()
        data.update(fields)
        self.put("settings", data, None, f"settings-{self.user_id}")

    def marks(self):
        """Bookmarks (8e7f3e21), see marks.py."""
        return marks.of(self.settings())

    def set_marks(self, wanted):
        data = self.settings()
        data.pop("marks", None)          # without any the list goes
        if wanted:
            data["marks"] = wanted
        self.put("settings", data, None, f"settings-{self.user_id}")

    def mark_usable(self, mark):
        return marks.usable(mark, lambda note_id: (self.get(note_id) or {}).get("data"))

    def pro_features(self):
        """Profi-Funktionen (code colors, footnotes …): off by default so the app stays simple
        ("Tante Erna" first); a setting of the account, so every device follows."""
        return bool(self.settings().get("pro"))

    def set_pro_features(self, on):
        self.update_settings(pro=bool(on))

    def keyfile_saved(self):
        return bool(self.settings().get("keyfile_saved"))

    def mark_keyfile_saved(self):
        self.update_settings(keyfile_saved=time.time())

    def keyfile_hint_due(self):
        """A gentle reminder once the account has been in use for a few days."""
        if not self.server or self.keyfile_saved():
            return False
        data = self.settings()
        if not data.get("since"):
            self.update_settings(since=time.time())
            return False
        return time.time() - data["since"] > 3 * 86400 and time.time() > data.get("keyfile_hint_until", 0)

    def snooze_keyfile_hint(self):
        self.update_settings(keyfile_hint_until=time.time() + 30 * 86400)

    # ========================================================
    # NOTIFICATIONS
    # ========================================================

    def connect(self, callback):
        self.listeners.append(callback)

    def connect_status(self, callback):
        self.status_listeners.append(callback)

    def connect_channels(self, callback):
        self.channel_listeners.append(callback)

    def emit(self, ids):
        for callback in list(self.listeners):
            callback(set(ids))

    def emit_from_thread(self, ids):
        """Tell the window. The first change shows at once, a quick series of them every EMIT_PAUSE_MS together."""
        with self.emit_lock:
            waiting = bool(self.emit_ids)
            self.emit_ids |= set(ids)
            if waiting or not self.emit_ids:
                return
            pause = max(0, int(self.emit_next - time.monotonic() * 1000))
        GLib.timeout_add(pause, self.emit_collected)

    def emit_collected(self):
        with self.emit_lock:
            ids, self.emit_ids = self.emit_ids, set()
            self.emit_next = time.monotonic() * 1000 + EMIT_PAUSE_MS
        self.emit(ids)
        return False

    def set_online(self, online):
        if online != self.online:
            self.online = online
            GLib.idle_add(lambda: ([callback(online) for callback in self.status_listeners], False)[1])

    # ========================================================
    # BACKGROUND WORK
    # ========================================================

    def start(self):
        if self.threads or not self.api:
            return
        if self.stopping.is_set():
            self.stopping = threading.Event()          # the threads of before keep theirs: they must not go on for another account
        self.retry_rejected()   # the server may have more room or know the person by now
        self.withdraw_locked()   # card d614aaa6
        for target in (self.push_loop, self.pull_loop, self.channel_loop, self.repair_files):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)
        self.wake.set()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        self.threads = []

    def push_loop(self):
        delay, stopping = 2, self.stopping
        while not stopping.is_set():
            self.wake.wait(30)
            self.wake.clear()
            if stopping.is_set():
                return
            time.sleep(0.6)
            used = self.api.token if self.api else None
            try:
                self.push_once()
                delay = 2
            except OfflineError:
                self.set_online(False)
                time.sleep(delay)
                delay = min(delay * 2, 60)
                self.wake.set()
            except ApiError as error:
                if error.status == 401:
                    if not self.sign_in_again(used):
                        self.pause_unknown(stopping)
                    self.wake.set()
                    continue
                time.sleep(5)
            except Exception as error:
                print("LiNotes: Fehler beim Senden:", repr(error))
                time.sleep(5)
                self.wake.set()

    def next_batch(self):
        """The oldest waiting changes that fit into one request; those the server refused wait for the user."""
        batch, size = [], 0
        for change in self.state["pending"]:
            if change.get("rejected") or change["kind"] != "share" and change.get("share") in self.state["lost_shares"] and not self.is_mine(change["share"]):
                continue
            size += len(json.dumps(change["data"]))
            if batch and (size > BATCH_BYTES or len(batch) >= self.batch_limit):
                break
            batch.append(copy.deepcopy(change))
        return batch

    def push_once(self):
        with self.send_lock:
            self.send_batch()

    def send_last(self, wait=3):
        """On quitting: what was just typed still goes out, if the server answers soon. Otherwise it waits on the disk."""
        if self.api is None or not self.next_batch():
            return

        def send():
            try:
                self.push_once()
            except Exception as error:
                print("LiNotes: Beim Beenden nicht gesendet:", repr(error))
        last = threading.Thread(target=send, daemon=True)
        last.start()
        last.join(wait)

    def deliver_share(self, share_id):
        """The server takes files for a share only once it knows it. Sharing a note with a picture for the first time
        uploaded the picture first: refused, and nobody else could ever open it (card 8c843b1c)."""
        for _attempt in range(100):
            with self.lock:
                waiting = next((c for c in self.state["pending"] if c["id"] == share_id), None)
            if waiting is None or waiting["base"]:
                return
            if waiting.get("rejected"):
                raise ApiError(403, waiting["rejected"])
            self.push_once()
        raise OfflineError()

    def send_batch(self):
        with self.lock:
            state, batch = self.state, self.next_batch()
            if not batch:
                return
            # Noted before sending: if the answer gets lost, my own version on the server is not taken for someone else's.
            going = {change["id"]: fingerprint_of(change) for change in batch}
            pending = self.state["pending"]
            for index, change in enumerate(pending):
                mark = going.get(change["id"])
                if mark and mark not in (change.get("sent") or []):
                    pending[index] = dict(change, sent=(change.get("sent") or [])[-4:] + [mark])
        try:
            self.save()
        except OSError as error:
            print("LiNotes: Speichern vor dem Senden fehlgeschlagen:", error)   # e.g. disk full – sending is worth more now
        wire = [{**{k: v for k, v in change.items() if k not in LOCAL_FIELDS}, "strict": change["kind"] in STRICT_KINDS}
                for change in batch]
        try:
            answer = self.api.push(wire, state["epochs"], self.seen())
            results = answer["results"]
            self.batch_limit = 200
        except ApiError as error:
            if error.code == "rewound":
                self.pull_once()          # reads everything again, then these changes go out
                self.wake.set()
                return
            if error.status != 413:
                raise
            if len(batch) > 1:
                # Too much at once for this server: smaller portions, so that one large change does not hold up the others.
                self.batch_limit = len(batch) // 2
                self.wake.set()
                return
            answer, results = {}, [{"status": "too-large"}]
        changed = set()
        conflicts = []
        rescue = []
        with self.lock:
            if self.state is not state:
                return          # signed out meanwhile (72d425ec)
            self.know_epoch(answer.get("epoch"))
            for sent, result in zip(batch, results):
                status = result.get("status")
                pending = self.state["pending"]
                index = next((i for i, c in enumerate(pending) if c["id"] == sent["id"]), None)
                if status == "conflict":
                    conflicts.append(sent)   # stays in line until it is settled (card 8c843b1c)
                    continue
                if status == "ok":
                    stored = {k: sent[k] for k in ("id", "kind", "share", "data", "deleted")}
                    owner = self.plain.get(sent["id"], {}).get("owner", self.user_id)
                    stored.update(owner=owner, version=result["version"],
                                  updated=time.time(), updated_by=self.user_id)
                    self.state["remote"][sent["id"]] = stored
                    if sent["deleted"]:
                        self.note_fallen(sent["id"], sent["kind"], sent.get("ancestor"), result["version"])
                    if sent["id"] in self.plain:
                        self.plain[sent["id"]]["version"] = result["version"]
                    if index is not None:
                        current = pending[index]
                        if current["data"] == sent["data"] and current["deleted"] == sent["deleted"]:
                            del pending[index]
                        else:
                            # Replaced as a whole, never changed inside: save() writes them without the lock.
                            pending[index] = dict(current, base=result["version"],
                                                  ancestor={"data": sent["data"], "share": sent.get("share")}, sent=None)
                    continue
                # Refused: the own version stays until the user decides (card 8c843b1c).
                print("LiNotes: Server lehnt ab:", sent["id"], status)
                changed.add(sent["id"])
                if index is None:
                    continue
                current = pending[index]
                if current["deleted"]:
                    del pending[index]
                elif status == "forbidden" and self.is_foreign(current):
                    # Someone else's object that is out of reach: it will never be accepted under this id.
                    rescue += self.rescue(current)
                    del pending[index]
                elif current["data"] == sent["data"]:
                    pending[index] = dict(current, rejected=status or "invalid")
        self.set_online(True)
        failed = None
        for sent in conflicts:
            try:
                rescue += self.resolve_conflict(sent, changed)
                changed.add(sent["id"])
            except ApiError as error:
                failed = error   # nothing is lost: the change is still waiting and is tried again
        if changed:
            self.rebuild(changed)
        self.save_or_tell()          # no room is no reason to forget what comes after
        self.finish_rescue(rescue)
        if changed:
            self.emit_from_thread(changed | {copy_id for copy_id, _share in rescue})
        if failed is not None:
            raise failed
        with self.lock:
            if any(not change.get("rejected") for change in self.state["pending"]):
                self.wake.set()

    def is_foreign(self, change):
        known = self.state["remote"].get(change["id"]) or self.plain.get(change["id"])
        return known is not None and known["owner"] != self.user_id

    def deletion_holds(self, change, remote):
        """The server has a newer version than the one deleted here. It is still deleted if that one is mine from before or says
        nothing new; what was written meanwhile stays, as it does when the deletion comes first (card e83048c3)."""
        origin = change.get("ancestor")
        if remote["deleted"] or change["kind"] == "share" or fingerprint_of(remote) in (change.get("sent") or []):
            return True
        if not origin or origin["share"] != remote.get("share"):
            return False
        if origin["data"] == remote["data"]:
            return True
        before, now = self.ancestor(change), self.decrypt(remote)
        return before is not None and now is not None and same_but_sorted(before, now["data"])

    def note_fallen(self, object_id, kind, origin, version):
        """A list, board or column is gone: remembered, in case something in it turns out to be alive (card e83048c3)."""
        if kind in CHILDREN and kind != "folder" or kind == "column":
            if origin:
                self.fallen[object_id] = {"kind": kind, "data": origin["data"], "share": origin.get("share"), "version": version}

    def bring_back_around(self, kind, data, changed):
        """What [data] lies in comes back with the same id – alone, without what else was deleted in it. Under the lock."""
        for field in CONTAINERS.get(kind, ()):
            object_id = data.get(field)
            if not isinstance(object_id, str):
                continue
            pending = self.state["pending"]
            index = next((i for i, c in enumerate(pending) if c["id"] == object_id), None)
            known, lost = self.state["remote"].get(object_id), self.fallen.get(object_id)
            if index is not None and not pending[index]["deleted"]:
                continue
            if index is not None and known is not None and not known["deleted"]:
                del pending[index]                       # its deletion was still waiting
                plain = self.decrypt(known)
                if plain is not None:
                    self.plain[object_id] = plain
            elif lost is not None and (known is None or known["deleted"]):
                plain = self.decrypt(dict(lost, id=object_id, owner=(known or {}).get("owner", self.user_id), deleted=False,
                                          updated=0, updated_by=self.user_id))
                if plain is not None:
                    self.put(lost["kind"], plain["data"], lost["share"], object_id, notify=False)
            else:
                continue
            changed.add(object_id)
            self.fallen.pop(object_id, None)
            if plain is not None:
                self.bring_back_around(plain["kind"], plain["data"], changed)

    def bring_back_fallen(self, before, changed):
        """After a pull: something changed elsewhere after its list, board or column was deleted, or a change to it is waiting
        here. [before]: the versions this answer replaced. Under the lock."""
        waiting = {c["id"]: c for c in self.state["pending"] if not c["deleted"]}
        for object_id in set(before) | set(waiting):
            obj = self.plain.get(object_id)
            if obj is None or obj["deleted"] or obj["kind"] not in CONTAINERS:
                continue
            fallen = [self.fallen[obj["data"].get(f)] for f in CONTAINERS[obj["kind"]]
                      if isinstance(obj["data"].get(f), str) and obj["data"].get(f) in self.fallen]
            if not fallen:
                continue
            if object_id in waiting:
                old = self.ancestor(waiting[object_id])
            elif obj["version"] > min(one["version"] for one in fallen):
                old = before[object_id] and self.decrypt(before[object_id])
                old = old["data"] if old and not old["deleted"] else None
            else:
                continue
            if old is None or not same_but_sorted(old, obj["data"]):
                self.bring_back_around(obj["kind"], obj["data"], changed)

    def resolve_conflict(self, sent, changed=None):
        """The object was changed meanwhile, by someone else or on another device of mine: put both together, and keep
        ours as a copy where that is not possible (card bb77f3d7). Ours leaves the line only in the step that keeps it;
        if the server does not answer, everything stays as it is (card 8c843b1c). Returns what finish_rescue needs."""
        state = self.state
        try:
            remote = self.api.get_object(sent["id"])
        except ApiError as error:
            if error.status != 404:
                raise
            remote = None   # deleted for us or no longer shared with us
        with self.lock:
            if self.state is not state:
                return []          # signed out meanwhile (72d425ec)
            pending = self.state["pending"]
            index = next((i for i, c in enumerate(pending) if c["id"] == sent["id"]), None)
            if index is None:
                return []
            current = pending[index]   # maybe edited further while the request was running
            if remote is None:
                result = self.rescue(current)
                del pending[index]
                self.state["remote"].pop(sent["id"], None)
                return result
            self.state["remote"][remote["id"]] = remote
            origin = {"data": remote["data"], "share": remote.get("share")}
            if not current["deleted"] and origin == {"data": current["data"], "share": current.get("share")}:
                del pending[index]   # it had arrived, only the answer had not
                return []
            if current["deleted"] and not self.deletion_holds(current, remote):
                del pending[index]
                theirs = self.decrypt(remote)
                if theirs is not None:
                    self.bring_back_around(remote["kind"], theirs["data"], changed if changed is not None else set())
                return []
            if current["deleted"] or fingerprint_of(remote) in (current.get("sent") or []) or origin == current.get("ancestor"):
                # Mine from before, or a new version number without new content (someone joined the share).
                pending[index] = dict(current, base=remote["version"], ancestor=origin, sent=None)
                return []
            mine, theirs = self.decrypt(self.pending_as_remote(current)), self.decrypt(remote)
            if mine is None or theirs is None:
                pending[index] = dict(current, rejected="unreadable")
                return []
            before = self.ancestor(current)
            data, copy_needed = merge(current["kind"], before, mine["data"], theirs["data"], _(" (Konflikt)").strip())
            # Moving between shares is up to the owner; everyone else follows.
            moved = theirs["owner"] == self.user_id and current.get("share") != (current.get("ancestor") or {}).get("share")
            share = current.get("share") if moved else remote.get("share")
            del pending[index]
            self.plain[remote["id"]] = theirs
            todo = []
            if copy_needed:
                made = self.put(current["kind"], self.marked_copy(mine["data"]), mine.get("share"), notify=False)
                self.kept_copies.append(self.title_of(made))
            if data != theirs["data"] or share != remote.get("share"):
                self.put(current["kind"], data, share, remote["id"], notify=False)
                if share != remote.get("share"):
                    todo.append((remote["id"], remote.get("share")))   # their files need the new key
            return todo

    def put_over(self, object_id, before, data):
        """Save [data], made from [before] in an open editor or dialog, although the object may have changed meanwhile:
        both are combined (card bb77f3d7). Returns the object as it is now."""
        with self.lock:
            current = self.get(object_id)
            if current is None:
                return None
            merged, copy_needed = merge(current["kind"], before, data, current["data"], _(" (Konflikt)").strip())
            if copy_needed:
                made = self.put(current["kind"], self.marked_copy(data), current.get("share"), notify=False)
                self.kept_copies.append(self.title_of(made))
                self.emit_from_thread({made["id"]})
            if merged != current["data"]:
                return self.put(current["kind"], merged, current.get("share"), object_id, notify=False)
            return current

    @staticmethod
    def marked_copy(data):
        """A note's data for the copy that keeps our version, marked in its first line."""
        data = copy.deepcopy(data)
        data["conflict"] = True
        data.pop("day", None)           # the other one is the note of the day (34ea608b)
        if data.get("enc"):
            data["title"] = (data.get("title") or "") + _(" (Konflikt)")
            return data
        block = next((b for b in data.get("body") or [] if b.get("x") is not None), None)
        if block is not None:
            block["x"] += _(" (Konflikt)")
        else:
            for key in ("title", "name", "text"):
                if isinstance(data.get(key), str):
                    data[key] += _(" (Konflikt)")
                    break
        return data

    # --- changes the server does not take (card 8c843b1c) ---------

    # Fields with text someone wrote by hand – worth a copy when the original is out of reach.
    TEXT_FIELDS = {"card": ("title", "notes", "impact", "verification"), "item": ("text",), "list": ("name",),
                   "board": ("name",), "folder": ("name",), "column": ("name",), "plan": ("name",)}

    def rescue(self, change):
        """Text written into an object of someone else that we can no longer change: keep it as a private note. Call with
        the lock held, before the share's key is forgotten. Returns [(id of the copy, share its files were in)]."""
        mine = self.decrypt(self.pending_as_remote(change))
        if mine is None or mine["deleted"]:
            return []
        data, before = mine["data"], self.ancestor(change)
        if change["kind"] == "note":
            if before is not None and all(before.get(key) == data.get(key) for key in ("body", "enc")):
                return []
            copied = self.marked_copy(data)
            copied.pop("trashed", None)
        else:
            fields = [key for key in self.TEXT_FIELDS.get(change["kind"], ())
                      if data.get(key) and (before is None or before.get(key) != data[key])]
            if not fields:
                return []
            title = data.get("title") or data.get("name") or data["text"]
            lines = [str(title) + _(" (Konflikt)")]
            for key in fields:
                if data[key] != title:
                    lines += str(data[key]).splitlines()
            copied = {"body": [{"t": "title" if number == 0 else "body", "x": line} for number, line in enumerate(lines)], "conflict": True}
        copied["folder"] = f"notes-{self.user_id}"
        copied["modified"] = time.time()
        made = self.put("note", copied, None, notify=False)
        self.rescued.append(self.title_of(made))
        return [(made["id"], change.get("share"))]

    def finish_rescue(self, copies):
        """Pictures and files of objects that got another share: encrypt them with its key – over the network, so without the lock."""
        for copy_id, share in copies:
            made = self.get(copy_id)
            if made is None or not any(block.get("f") for block in made["data"].get("body") or []):
                continue
            try:
                data = self.rekey_files(dict(made, share=share), made.get("share"))
            except (ApiError, OSError) as error:
                print("LiNotes: Dateien der Kopie konnten nicht übertragen werden:", repr(error))
                continue
            with self.lock:
                now = self.get(copy_id)
                if now is not None and now["data"] == made["data"]:
                    self.put(now["kind"], data, now.get("share"), copy_id, notify=False)

    def ancestor(self, change):
        """The data this change started from (None: unknown or new)."""
        origin = change.get("ancestor")
        if not origin:
            return None
        plain = self.decrypt(dict(self.pending_as_remote(change), data=origin["data"], share=origin["share"], deleted=False))
        return plain["data"] if plain else None

    @staticmethod
    def title_of(obj):
        data = obj["data"]
        first = next((block["x"].strip() for block in data.get("body") or [] if (block.get("x") or "").strip()), "")
        return first or data.get("title") or data.get("name") or data.get("text") or ""

    def rejected(self):
        """[(id, kind, title, reason)] of the changes the server refused."""
        with self.lock:
            return [(change["id"], change["kind"], self.title_of(self.plain.get(change["id"]) or {"data": {}}), change["rejected"])
                    for change in self.state["pending"] if change.get("rejected")]

    def retry_rejected(self):
        with self.lock:
            self.state["pending"] = [{k: v for k, v in change.items() if k != "rejected"} for change in self.state["pending"]]
        self.wake.set()

    def discard_rejected(self, object_id):
        """The user gives up the own version: the server's is shown again."""
        with self.lock:
            self.state["pending"] = [change for change in self.state["pending"]
                                     if not (change["id"] == object_id and change.get("rejected"))]
        self.rebuild({object_id})
        self.save_soon()
        self.emit({object_id})

    def pull_loop(self):
        delay, stopping = 2, self.stopping
        while not stopping.is_set():
            used = self.api.token if self.api else None
            try:
                self.pull_once(wait=25)
                self.set_stranger(False)
                delay = 2
            except OfflineError:
                if not stopping.is_set():
                    self.set_online(False)
                stopping.wait(delay)
                delay = min(delay * 2, 60)
            except ApiError as error:
                if error.status == 401:
                    if not self.sign_in_again(used):
                        self.pause_unknown(stopping)
                    continue
                stopping.wait(10)
            except Exception as error:
                print("LiNotes: Fehler beim Abrufen:", repr(error))
                stopping.wait(5)

    def pull_once(self, wait=0):
        state = self.state
        response = self.api.pull(state["cursor"], wait, state["epochs"], self.seen())
        if response.get("rewound") is not None:
            self.read_again(response["rewound"], response["epoch"])
            return
        with self.lock:
            if self.state is not state:
                return          # signed out while the server was thinking: names and notes of that account do not come back (72d425ec)
            self.know_epoch(response.get("epoch"))
            changed, rescue = self.take_answer(response)
        self.set_online(True)
        self.save_or_tell()
        self.finish_rescue(rescue)
        if changed:
            self.follow_moved_shares()   # card 5939587a
            self.emit_from_thread(changed)
        if response.get("more"):
            self.pull_once()
        elif state["files_again"]:
            self.send_files_again()

    # --- the server went back to an older backup (card e7b89296) ---

    def seen(self):
        """The highest version this device has from the server."""
        with self.lock:
            return max([self.state["cursor"], *(item.get("version", 0) for item in self.state["remote"].values())])

    def know_epoch(self, epoch):
        if epoch and epoch not in self.state["epochs"][-1:]:
            self.state["epochs"] = [known for known in self.state["epochs"] if known != epoch][-19:] + [epoch]

    def is_mine(self, share_id):
        share = self.state["remote"].get(share_id) or self.plain.get(share_id)
        return share is not None and share["owner"] == self.user_id

    def read_again(self, fork, epoch):
        """An older backup was put back on the server. Everything up to version [fork] is the same on both sides (0: unknown). What this device
        has from after that goes out once more, deletions as well. Where the server was written on meanwhile, both versions stay, and a deletion
        does not count any more."""
        with self.send_lock:
            if self.read_again_at is not None and time.monotonic() - self.read_again_at < REWIND_PAUSE:
                raise ApiError(503, "rewound-again")          # the loops wait and ask later
            state, answer, objects = self.state, {"cursor": 0, "more": True}, []
            while answer.get("more"):
                answer = self.api.pull(answer["cursor"], 0, [epoch], 0)
                if answer.get("epoch") != epoch:
                    return          # restarted while reading: the next pull begins anew
                objects += answer["objects"]
            with self.lock:
                if self.state is not state:
                    return          # signed out meanwhile
                there = {item["id"]: item for item in objects if item["updated"]}          # 0: it only left a share of mine
                remote, pending, shares, again = state["remote"], state["pending"], [], []
                kept = set()
                for object_id, ours in list(remote.items()):
                    theirs = there.get(object_id)
                    index = next((i for i, c in enumerate(pending) if c["id"] == object_id), None)
                    if theirs is None and ours["version"] > fork:
                        if ours["deleted"]:
                            del remote[object_id]
                            continue
                        # The server does not know it. Its number there is gone, and someone else's comes back from its owner.
                        remote[object_id] = ours = dict(ours, version=0)
                        kept.add(object_id)
                        if index is not None and pending[index]["deleted"]:
                            del pending[index], remote[object_id]
                        elif ours["owner"] != self.user_id:
                            if index is not None:
                                pending[index] = dict(pending[index], base=0, sent=None)
                        elif index is not None:
                            pending[index] = {k: v for k, v in pending[index].items() if k not in ("ancestor", "sent")} | {"base": 0}
                        else:
                            (shares if ours["kind"] == "share" else again).append(self.once_more(ours, 0))
                        continue
                    if theirs is None or ours["version"] <= fork or all(ours.get(key) == theirs.get(key) for key in ("data", "share", "deleted")):
                        if index is not None and theirs is not None and ours["version"] > fork:
                            pending[index] = dict(pending[index], base=theirs["version"], sent=None)
                        continue
                    older = theirs["version"] <= fork if fork else theirs["updated"] < ours["updated"]
                    origin = None if theirs["deleted"] or not older else {"data": theirs["data"], "share": theirs.get("share")}
                    if index is not None:
                        pending[index] = dict(pending[index], base=theirs["version"] if older else 0, ancestor=origin, sent=None)
                    elif ours["deleted"]:
                        # updated 0: nobody deleted it, it only left a share I am in
                        if fork and older and not theirs["deleted"] and ours["updated"] and (ours["kind"] != "share" or ours["owner"] == self.user_id):
                            again.append({"id": object_id, "kind": ours["kind"], "share": theirs.get("share"), "data": {}, "deleted": True,
                                          "base": theirs["version"], "updated": ours["updated"], "ancestor": origin})
                    elif ours["kind"] == "share" and ours["owner"] != self.user_id or not older and ours["kind"] not in STRICT_KINDS:
                        continue
                    else:
                        (shares if ours["kind"] == "share" else again).append(self.once_more(ours, theirs["version"] if older else 0, origin))
                state["pending"] = shares + again + pending
                state["lost_shares"] = [object_id for object_id in remote if object_id in kept | set(state["lost_shares"]) and object_id not in there and remote[object_id]["kind"] == "share"]
                state["files_again"] = sorted({change["id"] for change in again if not change["deleted"]} | set(state["files_again"]))
                state["epochs"] = [epoch]
                self.older_backup, self.read_again_at = True, time.monotonic()
                print(f"LiNotes: Auf dem Server liegt eine ältere Sicherung, {len(shares) + len(again)} neuere Stände werden noch einmal übertragen.")
                changed, rescue = self.take_answer(dict(answer, objects=[item for item in objects if item["updated"] or item["id"] not in kept]))
                self.rebuild()
                changed |= kept
        self.set_online(True)
        self.save_or_tell()
        self.finish_rescue(rescue)
        self.emit_from_thread(changed)
        GLib.idle_add(lambda: ([callback() for callback in self.stranger_listeners], False)[1])
        self.wake.set()

    def once_more(self, ours, base, origin=None):
        change = {"id": ours["id"], "kind": ours["kind"], "share": ours.get("share"), "data": ours["data"], "deleted": False,
                  "base": base, "updated": ours["updated"]}
        if ours["kind"] == "share":
            keys = (self.plain.get(ours["id"]) or {"data": {}})["data"].get("keys", {})
            change["members"] = [int(uid) for uid in keys if int(uid) != self.user_id]
        if origin:
            change["ancestor"] = origin
        return change

    def send_files_again(self):
        """Pictures and files from after the backup are missing on the server. Those this device still has are uploaded again."""
        for object_id in list(self.state["files_again"]):
            obj = self.get(object_id)
            better = {}
            for block in self.file_blocks(obj["data"]) if obj and not obj["deleted"] else []:
                file_id, _sep, name = block["f"].partition(":")
                if file_id == "local":
                    continue
                try:
                    self.api.download(plain_name(file_id))
                except ApiError as error:
                    if error.status not in (403, 404):
                        raise
                    try:
                        content = self.files.get(plain_name(name or file_id), lambda: (_ for _ in ()).throw(FileNotFoundError(name))).read_bytes()
                    except OSError:
                        continue          # not here either
                    better[block["f"]] = self.upload_file(content, obj.get("share"))
            with self.lock:
                now = self.get(object_id)
                if better and now is not None and not now["deleted"] and now.get("share") == obj.get("share"):
                    data = copy.deepcopy(now["data"])
                    for block in self.file_blocks(data):
                        block["f"] = better.get(block["f"], block["f"])
                    self.put(now["kind"], data, now.get("share"), object_id, notify=False)
                self.state["files_again"] = [other for other in self.state["files_again"] if other != object_id]
            if better:
                self.emit_from_thread({object_id})
            self.save_soon()

    def take_answer(self, response):
        """Put a pull's answer into the state. Returns the changed ids and what finish_rescue needs."""
        changed, rescue = set(), []
        remote, before = self.state["remote"], {}
        for item in response["objects"]:
            old = before[item["id"]] = remote.get(item["id"])
            if not item["deleted"]:
                self.fallen.pop(item["id"], None)
            elif item["updated"] and old is not None and not old["deleted"]:      # 0: it only left a share of mine
                self.note_fallen(item["id"], old["kind"], old, item["version"])
            remote[item["id"]] = item
            changed.add(item["id"])
        # Drop what is no longer shared with us.
        member = set(response.get("shares", []))
        # After an older backup the server does not know these shares until their owner has sent them again. Until then they stay.
        self.state["lost_shares"] = [share for share in self.state["lost_shares"] if share not in member]
        member |= set(self.state["lost_shares"])
        gone = {object_id for object_id, item in remote.items()
                if item.get("share") and item["share"] not in member and item.get("owner") != self.user_id}
        # Our waiting changes in there would be refused, and the key is about to go (card 8c843b1c).
        for change in [c for c in self.state["pending"] if c["id"] in gone]:
            rescue += self.rescue(change)
            self.state["pending"].remove(change)
        for object_id in gone:
            del remote[object_id]
            changed.add(object_id)
        self.state["member_shares"] = sorted(member)
        self.state["cursor"] = response["cursor"]
        if response.get("users"):
            self.state["users"] = response["users"]
        if changed:
            self.rebuild(changed)
        if self.fallen:
            self.bring_back_fallen(before, changed)
        return changed | {copy_id for copy_id, _share in rescue}, rescue

    def sync_now(self):
        if not self.api:
            return
        self.push_once()
        self.pull_once()

    def channel_loop(self):
        """Watch for devices that want to join and people who want to verify."""
        stopping = self.stopping
        while not stopping.is_set():
            try:
                for channel in self.api.channels():
                    if channel["channel"] not in self.seen_channels:
                        self.seen_channels.add(channel["channel"])
                        # Someone new (e.g. just registered): refresh the list of people first.
                        if channel.get("from") and self.user_by_id(channel["from"]) is None:
                            try:
                                self.pull_once()
                            except Exception:
                                pass
                        GLib.idle_add(lambda c=channel: ([cb(c) for cb in self.channel_listeners], False)[1])
            except Exception:
                pass
            stopping.wait(4)

    def sign_in_again(self, used):
        """The server does not accept the sign-in of this device. No device can be signed out from another one, so this never means "clean
        up here": the server has an empty data directory, an older backup, or the account was deleted there. Everything stays, the keys as
        well. If the server still opens this very account with its key (an older backup), syncing goes on with a new sign-in. [used]: the one refused."""
        with self.asking:
            api, me, account, identity, now = self.api, self.user, self.account, self.identity, time.monotonic()
            if api is None or me is None or account is None or identity is None:
                return False
            if api.token != used:
                return True          # the other loop just did
            if self.signed_in_at is not None and now - self.signed_in_at < 60:
                return False
            # Every wrong answer counts on the server, for all devices behind one address.
            if self.stranger and self.asked_at is not None and now - self.asked_at < 900:
                return False
            self.asked_at = now
            try:
                answer = Api(api.server).login(me["username"], account.auth, device_name())
            except ApiError as error:
                if error.status == 401 and api is self.api:
                    self.set_stranger(True)
                return False
            # The name alone proves nothing: somebody else may have taken it on a new server.
            same = answer["user"]["id"] == me["id"] and answer["identity"]["pub"] == identity.public
            if not same or api is not self.api:
                try:
                    Api(api.server, answer["token"]).logout()
                except ApiError:
                    pass
                if api is self.api:
                    self.set_stranger(True)
                return False
            api.token = answer["token"]
            store_credentials(self.server, me["username"], api.token, account.secret)
            self.signed_in_at = now
            self.set_stranger(False)
            return True

    def ask_again(self):
        """"Try again", blocking: the next question does not wait for its time. Returns whether the server knows the account now."""
        self.asked_at, self.tapped_at = None, time.monotonic()
        used = self.api.token if self.api else None
        try:
            self.pull_once()
            self.set_stranger(False)
        except ApiError as error:
            if error.status == 401:
                self.sign_in_again(used)
        self.tries += 1          # the loops do not wait any longer either
        return not self.stranger

    def may_ask(self):
        """Every wrong answer counts on the server, and after ten in a quarter of an hour it refuses everybody behind this address.
        So at most every two minutes."""
        return self.tapped_at is None or time.monotonic() - self.tapped_at > 120

    def pause_unknown(self, stopping):
        self.set_online(False)
        end, seen = time.monotonic() + UNKNOWN_PAUSE, self.tries
        while time.monotonic() < end and self.tries == seen and not stopping.wait(min(0.5, UNKNOWN_PAUSE)):
            pass

    def set_stranger(self, stranger):
        if stranger != self.stranger:
            self.stranger = stranger
            GLib.idle_add(lambda: ([callback() for callback in self.stranger_listeners], False)[1])

    # ========================================================
    # FILES (encrypted with the key of their container)
    # ========================================================

    def fetch_file(self, reference, share=None):
        """Local path of a decrypted attachment (downloads if needed), in memory only (filestore.py): read it soon.
        `reference` is "<server file id>:<name>"; the name is the AAD."""
        file_id, _sep, name = reference.partition(":")
        file_id, name = plain_name(file_id), plain_name(name or file_id)

        def load():
            if file_id == "local":
                return e2e.open_bytes(self.key_for(None), within(LOCAL_FILES, name).read_bytes(), name)
            return e2e.open_bytes(self.key_for(share), self.api.download(file_id), name)
        return self.files.get(name, load)

    def upload_file(self, content, share=None, progress=None):
        # The file id is unknown before the upload, so the AAD is a
        # separate random name kept inside the encrypted note.
        name = new_id()
        blob = e2e.seal_bytes(self.key_for(share), content, name)
        if not self.server:
            # Without a server: keep it (encrypted) on this computer.
            LOCAL_FILES.mkdir(parents=True, exist_ok=True, mode=0o700)
            within(LOCAL_FILES, name).write_bytes(blob)
            file_id = "local"
        else:
            if share:
                self.deliver_share(share)
            file_id = self.api.upload(blob, share, progress=progress)
        self.files.put(name, content)
        return f"{file_id}:{name}"

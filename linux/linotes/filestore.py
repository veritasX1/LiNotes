"""Attachments on this computer (card 3f968267): on the disk only encrypted, with the key of the account; readable copies only
in the user's runtime folder, which lives in memory and is emptied by the system when one logs out of the computer.

    <cache>/vorrat/<name>       encrypted, so pictures are there without the network
    <memory>/files/<name>       readable, while LiNotes shows it
    <memory>/open/…             under its own name, while the quick look is open
    <memory>/weitergegeben/…    given to another app or copied: that app may read it later, so LiNotes leaves it alone"""

import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import e2e

ROOM = 200 * 1024 * 1024          # readable copies at most, the ones not used for longest go first
BEGUN = ".neu-"                    # a file that is being written; one that is still there after ABANDONED seconds never gets finished
ABANDONED = 3600
JUST_USED = 60                    # seconds in which somebody may still be reading a copy


def private(folder):
    """The folder, for this user only – also the ones above it that are new (mkdir gives the mode to the last one only)."""
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for folder in reversed(missing):
        folder.mkdir(mode=0o700, exist_ok=True)
    return missing[0] if missing else folder


NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")          # LiNotes has only ever made 32 hex digits, on every platform, and "local"


def plain_name(name):
    """[name] as it may stand in a folder and in an address; anything else counts as a file that cannot be read."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise e2e.CryptoError("no name of a file")
    return name


def within(folder, name):
    """The path of [name] in [folder], and really in there: no link leads anywhere else."""
    path = folder / plain_name(name)
    if path.resolve().parent != folder.resolve():
        raise e2e.CryptoError("no file of this folder")
    return path


def title_of(name):
    """What a file is called for people, as the last part of a path."""
    name = "".join(sign for sign in name.replace("\\", "/").rpartition("/")[2] if sign.isprintable()).strip() if isinstance(name, str) else ""
    if name in ("", ".", ".."):
        return "Datei"
    stem, dot, ending = name.rpartition(".")
    if not stem or len(ending) > 10:
        stem, dot, ending = name, "", ""
    while len((stem + dot + ending).encode()) > 200:
        stem = stem[:-1]
    return stem + dot + ending


class FileStore:

    def __init__(self, cache, memory, key):
        """[cache] and [memory]: functions giving the folders; [key]: the account's key, or None."""
        self.cache, self.memory, self.key = cache, memory, key
        self.lock = threading.RLock()

    @property
    def disk(self):
        return self.cache() / "vorrat"

    @property
    def shown(self):
        return self.memory() / "files"

    @property
    def old(self):
        """Where versions before 2.4 kept them, readable."""
        return self.cache() / "files"

    # --- reading and writing

    @staticmethod
    def _write(path, content, sync=False):
        """Whole or not at all, for this user only."""
        private(path.parent)
        fd, temp = tempfile.mkstemp(dir=path.parent, prefix=BEGUN)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                if sync:
                    handle.flush()
                    os.fsync(handle.fileno())
            os.replace(temp, path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise

    def _show(self, name, content):
        path = within(self.shown, name)
        self._make_room(len(content))
        try:
            self._write(path, content)
        except OSError:
            self._make_room(ROOM, spare=0)          # memory is full: everything else can be decrypted again
            self._write(path, content)
        return path

    def _make_room(self, size, spare=JUST_USED):
        try:
            there = sorted((p.stat().st_mtime, p.stat().st_size, p) for p in self.shown.iterdir())
        except FileNotFoundError:
            return
        total = size + sum(entry[1] for entry in there)
        for used, length, path in there:
            if total <= ROOM:
                return
            if time.time() - used >= spare:
                path.unlink(missing_ok=True)
                total -= length

    def _keep(self, name, content, sync=False):
        self._write(self.disk / name, e2e.seal_bytes(self.key(), content, name), sync)

    def _kept(self, name):
        """What is on the disk, or None (also when it is another account's)."""
        for path, sealed in ((within(self.disk, name), True), (within(self.old, name), False)):
            try:
                content = path.read_bytes()
                return e2e.open_bytes(self.key(), content, name) if sealed else content
            except (FileNotFoundError, e2e.CryptoError):
                continue
        return None

    def put(self, name, content):
        within(self.disk, name)
        with self.lock:
            try:
                self._keep(name, content)
            except OSError as error:          # disk full: it is on the server, or among the local files
                print("LiNotes: Datei nicht im Vorrat:", repr(error))
            return self._show(name, content)

    def get(self, name, load):
        """The path of a readable copy; load() → the content, if it is not on this computer yet."""
        path = within(self.shown, name)
        with self.lock:
            if path.exists():
                os.utime(path)
                return path
            content = self._kept(name)
            if content is not None:
                return self._show(name, content)
        content = load()          # may take long, others go on
        return self.put(name, content)

    # --- opened and given away

    def opened(self, path, name):
        """A copy under its own name for the quick look; close(copy) removes it."""
        folder = self.memory() / "open"
        private(folder)
        target = Path(tempfile.mkdtemp(dir=folder)) / title_of(name)
        shutil.copyfile(path, target)
        return target

    def print_folder(self):
        folder = self.memory() / "drucken"
        private(folder)
        return Path(tempfile.mkdtemp(dir=folder))

    def close(self, copy):
        if (self.memory() / "open") in Path(copy).parents:
            shutil.rmtree(Path(copy).parent, ignore_errors=True)

    def give_away(self, copy):
        """For another app: a copy LiNotes does not take away again. Anything not of ours is passed on as it is."""
        copy = Path(copy)
        if self.memory() not in copy.parents:
            return copy
        folder = self.memory() / "weitergegeben"
        private(folder)
        target = Path(tempfile.mkdtemp(dir=folder)) / copy.name
        shutil.copyfile(copy, target)
        return target

    # --- taking away

    def forget_shown(self, opened=True):
        """No readable copy stays but those given away: at the end, at the start (after a crash), when notes are locked."""
        with self.lock:
            for name in ("files", "open", "look", "drucken") if opened else ("files",):
                shutil.rmtree(self.memory() / name, ignore_errors=True)

    def forget_all(self):
        """Signed out: nothing of the account stays."""
        with self.lock:
            for folder in (self.disk, self.old, self.cache() / "open", self.cache() / "look", self.cache() / "recordings", self.memory()):
                shutil.rmtree(folder, ignore_errors=True)

    # --- from versions before 2.4

    def move_old(self, stopped=lambda: False):
        """What earlier versions left readable is encrypted, one file at a time: written, read again, compared, and only then
        the readable one goes. For a few pictures it may be the only one anybody can read (8c843b1c), so none is just
        deleted. Whatever fails (disk full) stays as it was until the next start. → how many are left"""
        for folder in ("open", "look", "recordings"):          # copies of others
            shutil.rmtree(self.cache() / folder, ignore_errors=True)
        self._drop_begun()
        try:
            names = sorted(self.old.iterdir(), key=lambda p: p.stat().st_size)          # small ones first: each makes room for the next
        except FileNotFoundError:
            return 0
        left = 0
        for path in names:
            if stopped() or self.key() is None:
                return left + 1
            try:
                if path.name.endswith(".preview.png"):          # drawn from a PDF, and drawn again
                    path.unlink()
                    continue
                with self.lock:
                    content = path.read_bytes()          # its name is from this very folder, whatever it looks like
                    if self._sealed(path.name) != content:
                        self._keep(path.name, content, sync=True)
                        if self._sealed(path.name) != content:
                            raise OSError("read back differently")
                    path.unlink()
            except OSError as error:
                left += 1
                print("LiNotes: Datei wird beim nächsten Start verschlüsselt:", repr(error))
            time.sleep(0.005)          # the window comes first
        if not left:
            shutil.rmtree(self.old, ignore_errors=True)
        return left

    def _drop_begun(self):
        """What LiNotes was writing when it crashed (eb29db70): the whole file is still where it came from."""
        for path in self.disk.glob(BEGUN + "*"):
            try:
                if time.time() - path.stat().st_mtime > ABANDONED:
                    path.unlink()
            except OSError as error:
                print("LiNotes: Angefangene Datei bleibt liegen:", type(error).__name__)

    def _sealed(self, name):
        try:
            return e2e.open_bytes(self.key(), (self.disk / name).read_bytes(), name)
        except (FileNotFoundError, e2e.CryptoError):
            return None

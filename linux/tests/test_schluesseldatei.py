"""Card 3be0aa6a: a damaged key file is refused with the same understandable words, at once, whatever is wrong with it – and a good one
still opens. Through the „Wiederherstellen“ step itself, without a window and without a server.   python3 tests/test_schluesseldatei.py"""
import copy
import json
import os
import sys
import tempfile
import time
from types import SimpleNamespace

TMP = tempfile.mkdtemp()
for name in ("DATA", "CONFIG", "CACHE"):
    os.environ[f"XDG_{name}_HOME"] = os.path.join(TMP, name)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gi  # noqa: E402
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from linotes import e2e, security_ui  # noqa: E402

PASS, SERVER = "richtig-und-lang", "http://127.0.0.1:9"
WORDS = security_ui._("Falsche Passphrase oder keine gültige Schlüsseldatei.")
dialog = next(c for c in vars(security_ui).values() if isinstance(c, type) and "choose_keyfile" in vars(c))
e2e.KEYFILE_ITERATIONS = 1000
account = e2e.Account.create()
GOOD = e2e.export_keyfile(SERVER, "probe", account, PASS)
text = json.dumps(GOOD)


class Api:
    def __init__(self, server):
        pass

    def login(self, *_args):
        return {}


def asynchronous(call, done):
    """Like dialogs.run_async: only an Exception is handed on, anything else ends the thread without a word."""
    try:
        result = call()
    except Exception as error:  # noqa: BLE001
        return done(None, error)
    done(result, None)


security_ui.Api, security_ui.run_async = Api, asynchronous


def changed(**values):
    return {**copy.deepcopy(GOOD), **values}


def without(name):
    return {k: v for k, v in GOOD.items() if k != name}


def sealed(content):
    key = e2e.PBKDF2HMAC(algorithm=e2e.hashes.SHA256(), length=32, salt=e2e.unb64(GOOD["salt"]), iterations=1000).derive(PASS.encode())
    return changed(box=e2e.seal(key, content, "linotes-key"))


secret = e2e.b64(account.secret)
fine = {"heil": GOOD, "mit Marke": b"\xef\xbb\xbf" + text.encode(), "ohne Rundenzahl": without("iterations"), "ohne Name außen": without("username"),
        "Server groß": None, "64 KB": text + " " * (64 * 1024 - len(text))}
broken = {
    "leer": b"", "Zufall": bytes(range(256)), "abgeschnitten": text[:len(text) // 2], "Nullen": b"\0" * 300, "UTF-16": text.encode("utf-16"),
    "Liste": [], "Text": '"abc"', "Zahl": "5", "null": "null", "tief verschachtelt": "[" * 100000,
    **{f"ohne {k}": without(k) for k in ("format", "salt", "box")},
    **{f"{k}: {v!r}": changed(**{k: v}) for k in ("salt", "box", "iterations", "format") for v in (None, [1], "xyz", "", {})},
    **{f"Runden {v}": changed(iterations=v) for v in (0, -5, 1e30, True, 5_000_001, 4 * 10**9, 10**30)},
    "Runden NaN": text.replace('"iterations": 1000', '"iterations": NaN'),
    "n ist Zahl": changed(box={**GOOD["box"], "n": 5}), "n zu kurz": changed(box={**GOOD["box"], "n": "AA=="}), "kein c": changed(box={"n": GOOD["box"]["n"]}),
    "c verändert": changed(box={**GOOD["box"], "c": ("B" if GOOD["box"]["c"][0] == "A" else "A") + GOOD["box"]["c"][1:]}),
    "Inhalt Liste": sealed([]), "Inhalt ohne Server": sealed({"username": "a", "secret": secret}),
    "Server null": sealed({"server": None, "username": "a", "secret": secret}), "Server ohne http": sealed({"server": "example.org", "username": "a", "secret": secret}),
    "Name leer": sealed({"server": SERVER, "username": " ", "secret": secret}), "über 64 KB": text + " " * (64 * 1024 + 1 - len(text)),
    "Name Zahl": sealed({"server": SERVER, "username": 5, "secret": secret}),
    "Geheimnis null": sealed({"server": SERVER, "username": "a", "secret": None}), "Geheimnis zu kurz": sealed({"server": SERVER, "username": "a", "secret": "AAAA"}),
}
fine["Server groß"] = sealed({"server": "HTTPS://Example.org", "username": "a", "secret": secret})
bad = []
for name, value in [*fine.items(), *broken.items()]:
    path = os.path.join(TMP, "probe.key")
    with open(path, "wb") as f:
        f.write(value if isinstance(value, bytes) else (value if isinstance(value, str) else json.dumps(value)).encode())
    said, began = [], time.time()
    me = SimpleNamespace(keyfile_path=path, passphrase_row=SimpleNamespace(get_text=lambda: PASS), keyfile_error=None,
                         fail=lambda _label, message: said.append(message), emit=lambda signal, *args: said.append((signal, args[2].secret)))
    try:
        dialog.restore(me)
    except BaseException as error:  # noqa: BLE001 – in the app the thread would end here, and nothing happens
        said.append(f"nichts geschieht ({type(error).__name__})")
    wanted = [("signed-in", account.secret)] if name in fine else [WORDS]
    if said != wanted or time.time() - began > 2:
        bad.append(f"{name}: {str(said)[:110]} nach {time.time() - began:.1f} s")
print("\n".join(bad) if bad else f"ok – Schlüsseldatei ({len(fine)} gute, {len(broken)} beschädigte)")
sys.exit(bool(bad))

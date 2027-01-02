"""Linux and Android read each other's encrypted data. shared/interop/linux*.json: written here (make_interop.py), android*.json:
written by the Android tests. Both are opened here – ours too, so that a changed format is noticed on this side first."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from linotes import e2e, vault  # noqa: E402

FOLDER = HERE.parent.parent / "shared" / "interop"


def rejected(kind, action):
    try:
        action()
    except kind:
        return True
    return False


def check_account(name, share, item, file, text, data, username, passphrase):
    s = json.loads((FOLDER / name).read_text())
    account = e2e.Account(e2e.unb64(s["secret"]))
    assert account.auth == s["auth"]
    identity = e2e.Identity.from_sealed(account, s["identity"])
    key = e2e.unwrap_key(identity, s["wrapped"], share)
    assert key == e2e.unb64(s["share_key"])
    assert e2e.open_sealed(key, s["sealed"], item)["text"] == text
    assert rejected(e2e.CryptoError, lambda: e2e.open_sealed(key, s["sealed"], "item-9|m")), "bound to its place"
    assert e2e.open_bytes(key, e2e.unb64(s["blob"]), file) == data
    _server, name_, again = e2e.import_keyfile(s["keyfile"], passphrase)
    assert (name_, again.secret) == (username, account.secret)
    assert rejected(e2e.CryptoError, lambda: e2e.import_keyfile(s["keyfile"], "falsch"))
    if "safety" in s:
        assert e2e.safety_number(identity.public, s["safety_other"]) == s["safety"]
        assert e2e.fingerprint(identity.public) == s["fingerprint"]
        assert hex(e2e.spake_w("123456", "kanal")) == s["spake_w"]


def check_vault(name, password, text):
    s = json.loads((FOLDER / name).read_text())
    assert vault.open_box(vault.unlock(s["vault"], password), s["box"])["body"][0]["x"] == text
    assert rejected(vault.WrongPassword, lambda: vault.unlock(s["vault"], "falsch"))


def main():
    check_account("linux.json", "share-x", "item-1|m", "file-1", "Milch äöü ß", b"bilddaten", "erika", "tresor-passphrase")
    check_vault("linux-tresor.json", "mein-geheimnis", "Geheim äöü")
    done = ["Linux"]
    missing = [n for n in ("android.json", "android-tresor.json") if not (FOLDER / n).exists()]
    if "android.json" not in missing:
        check_account("android.json", "share-y", "item-2|m", "file-2", "Butter / Brot ä", b"foto", "max", "zweite-passphrase")
    if "android-tresor.json" not in missing:
        check_vault("android-tresor.json", "android-geheim", "Von Android ß")
    if missing:
        print("NICHT GEPRÜFT, fehlt noch:", ", ".join(missing))
    else:
        done.append("Android")
    print("Gegenseitig lesbar, geprüft:", " und ".join(done))


if __name__ == "__main__":
    main()

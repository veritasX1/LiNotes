"""Writes shared/interop/linux.json and linux-tresor.json: what the Linux app encrypts, for the Android tests to open
(E2ETest.opensWhatLinuxWrote, InteropTest). Only fresh keys that belong to nobody. Run again only if a format changes:
    python3 tests/make_interop.py"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from linotes import e2e, vault  # noqa: E402

FOLDER = HERE.parent.parent / "shared" / "interop"


def account_file():
    account, identity, key, other = e2e.Account.create(), e2e.Identity(), e2e.new_key(), e2e.Identity().public
    return {
        "secret": e2e.b64(account.secret), "auth": account.auth,
        "identity": identity.export_sealed(account),
        "share_key": e2e.b64(key), "wrapped": e2e.wrap_key(key, identity.public, "share-x"),
        "sealed": e2e.seal(key, {"text": "Milch äöü ß"}, "item-1|m"),
        "blob": e2e.b64(e2e.seal_bytes(key, b"bilddaten", "file-1")),
        "keyfile": e2e.export_keyfile("https://x.example", "erika", account, "tresor-passphrase"),
        "safety_other": other, "safety": e2e.safety_number(identity.public, other),
        "fingerprint": e2e.fingerprint(identity.public),
        "spake_w": hex(e2e.spake_w("123456", "kanal")),
    }


def vault_file():
    box, key = vault.create_vault("mein-geheimnis")
    return {"vault": box, "box": vault.seal(key, {"body": [{"t": "title", "x": "Geheim äöü"}]})}


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, content in (("linux.json", account_file()), ("linux-tresor.json", vault_file())):
        (FOLDER / name).write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()

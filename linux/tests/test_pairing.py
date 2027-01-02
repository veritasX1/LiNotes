"""Pairing and verification against a real (local) server."""

import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "server"))

from werkzeug.serving import make_server

from linotes import e2e, pairing
from linotes.api import Api
from linotes_server.app import create_app


def start_server():
    app = create_app(tempfile.mkdtemp())
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return app, f"http://127.0.0.1:{server.server_port}"


def register(app, url, username):
    account = e2e.Account.create()
    identity = e2e.Identity()
    response = Api(url).register(app.store.create_invite(), username, username.title(), account.auth,
                                 identity.export_sealed(account), "test")
    return account, identity, Api(url, response["token"]), response["user"]["id"]


def test_link_and_verify():
    app, url = start_server()
    otto_account, otto_identity, otto, otto_id = register(app, url, "otto")
    erika_account, erika_identity, erika, erika_id = register(app, url, "erika")

    # --- link a new device with the right code ---
    new = pairing.NewDeviceLink(Api(url), "otto", "Ubuntu-Test")
    result = {}
    thread = threading.Thread(target=lambda: result.update(secret=new.wait()))
    thread.start()
    channel = otto.channels()[0]
    assert channel["purpose"] == "link"
    pairing.approve_link(otto, channel["channel"], new.code, otto_account)
    thread.join(10)
    assert result["secret"] == otto_account.secret

    # --- a wrong code fails on both sides and reveals nothing ---
    new = pairing.NewDeviceLink(Api(url), "otto", "Angreifer")
    outcome = {}
    def attempt():
        try:
            new.wait()
            outcome["new"] = "ok"
        except pairing.PairingError as error:
            outcome["new"] = str(error)
    thread = threading.Thread(target=attempt)
    thread.start()
    channel = [c for c in otto.channels() if c["channel"] == new.channel][0]
    wrong = "000000" if new.code != "000000" else "111111"
    try:
        pairing.approve_link(otto, channel["channel"], wrong, otto_account)
        outcome["old"] = "ok"
    except pairing.PairingError as error:
        outcome["old"] = str(error)
    thread.join(10)
    assert outcome["new"] != "ok" and outcome["old"] != "ok", outcome

    # --- verify each other ---
    users = otto.me()["users"]
    show = pairing.VerifyShow(otto, erika_id)
    got = {}
    thread = threading.Thread(target=lambda: got.update(otto=show.wait(otto_identity.public, users)))
    thread.start()
    request = [c for c in erika.channels() if c["purpose"] == "verify"][0]
    assert request["from"] == otto_id
    got["erika"] = pairing.verify_enter(erika, request["channel"], show.code, otto_id, erika_identity.public, users)
    thread.join(10)
    assert got["otto"] == e2e.fingerprint(erika_identity.public)
    assert got["erika"] == e2e.fingerprint(otto_identity.public)

    # --- a server that swaps keys is detected ---
    fake = e2e.Identity()
    tampered = [dict(u, identity=fake.public) if u["id"] == erika_id else u for u in users]
    show = pairing.VerifyShow(otto, erika_id)
    caught = {}
    def otto_side():
        try:
            show.wait(otto_identity.public, tampered)
            caught["otto"] = "trusted"
        except pairing.PairingError as error:
            caught["otto"] = str(error)
    thread = threading.Thread(target=otto_side)
    thread.start()
    request = [c for c in erika.channels() if c["channel"] == show.channel][0]
    try:
        pairing.verify_enter(erika, request["channel"], show.code, otto_id, erika_identity.public, users)
    except pairing.PairingError:
        pass
    thread.join(10)
    assert "passt nicht zu dem" in caught["otto"], caught
    print("Koppeln und Verifizieren: alle Tests bestanden")


if __name__ == "__main__":
    test_link_and_verify()

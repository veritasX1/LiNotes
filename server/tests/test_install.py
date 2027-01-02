"""install.sh zweimal hintereinander, in einem Wegwerf-Ordner statt im System (Karte fe2cde31).

Alle festen Pfade zeigen in den Ordner, und jedes Programm, das etwas am Rechner ändern würde, ist ein Ersatz.
Der Ersatz für certbot tut, was das echte tut: Er trägt HTTPS in die nginx-Datei ein.
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent
DOMAIN = "notizen.example.org"

STUBS = {
    "apt-get": "", "useradd": "", "systemctl": "", "nginx": "", "chown": "", "sleep": "",
    "runuser": '[ ! -e "$ROOT/platte-voll" ] || exit 1',
    "openssl": 'grep -q abgelaufen "${@: -1}" && exit 1',
    "id": '[ "$1" = -u ] && echo 0',
    "curl": """echo '{"protocol":2}'""",
    "sudo": "echo EINLADUNG",
    "python3": """[ "$1" = - ] && exec /usr/bin/python3 "$@"
if [ "$2" = venv ]; then mkdir -p "$3/bin"; printf '#!/bin/sh\\n' | tee "$3/bin/pip" > "$3/bin/python"; chmod 755 "$3/bin/pip" "$3/bin/python"; fi""",
    "certbot": """[ ! -e "$ROOT/kein-certbot" ] || exit 1
mkdir -p "$ROOT/etc/letsencrypt/live/$3"
echo gültig > "$ROOT/etc/letsencrypt/live/$3/fullchain.pem"
sed -i 's|^    listen 80;|    listen 443 ssl; # managed by Certbot\\n    ssl_certificate '"$ROOT/etc/letsencrypt/live/$3"'/fullchain.pem; # managed by Certbot|' "$ROOT/etc/nginx/sites-available/linotes" """,
}


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="linotes-install-"))
        self.addCleanup(shutil.rmtree, self.root)
        source = self.root / "quelle"
        shutil.copytree(SERVER, source, ignore=shutil.ignore_patterns("__pycache__", "venv"))
        script = (source / "install.sh").read_text()
        script = re.sub(r"(?<![\w.$}/])/(etc|opt|var/lib)/", lambda m: f"{self.root}/{m[1]}/", script)
        # keiner der Pfade darf ins echte System zeigen
        self.assertEqual([], re.findall(r"[\s\"'=](/(?:etc|opt|var|usr|srv|home)/\S*)", script.replace(str(self.root), "ORDNER").replace("/usr/sbin/nologin", "")))
        (source / "install.sh").write_text(script)
        for name in ("etc/systemd/system", "etc/nginx/sites-available", "etc/nginx/sites-enabled", "opt", "var/lib", "bin"):
            (self.root / name).mkdir(parents=True)
        for name, body in STUBS.items():
            stub = self.root / "bin" / name
            stub.write_text(f'#!/bin/bash\nROOT="{self.root}"\necho "{name} $*" >> "$ROOT/aufrufe"\n{body}\nexit 0\n')
            stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        self.site = self.root / "etc/nginx/sites-available/linotes"

    def run_it(self, *args):
        (self.root / "aufrufe").write_text("")
        done = subprocess.run(["bash", str(self.root / "quelle/install.sh"), *args], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}"})
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.somebody_registers()
        return done.stdout

    def somebody_registers(self):
        if not (self.data() / "linotes.db").exists():
            self.with_accounts(self.data(), 1)

    def data(self):
        unit = (self.root / "etc/systemd/system/linotes.service").read_text()
        return Path(re.search('^Environment="LINOTES_DATA=(.*)"$', unit, re.M)[1])

    def calls(self, name):
        return [line for line in (self.root / "aufrufe").read_text().splitlines() if line.startswith(name + " ")]

    def test_https_survives_the_update(self):
        self.assertIn("EINLADUNG", self.run_it(DOMAIN))
        self.site.write_text(self.site.read_text().replace("client_max_body_size 30m", "client_max_body_size 50m"))
        before = self.site.read_text()
        self.assertIn("listen 443 ssl", before)
        out = self.run_it(DOMAIN)
        self.assertEqual(before, self.site.read_text())
        self.assertEqual([], self.calls("certbot"))
        self.assertIn("auf dem neuen Stand", out)
        self.assertNotIn("EINLADUNG", out)

    def test_a_server_that_lost_https_gets_it_back(self):
        self.run_it(DOMAIN)
        # so ließ es install.sh bis 2.6 nach dem zweiten Lauf zurück: Zertifikat da, Datei nur mit Port 80
        text = re.sub(r".*managed by Certbot\n", "", self.site.read_text()).replace("server {\n", "server {\n    listen 80;\n")
        self.assertNotIn("443", text)
        self.site.write_text(text)
        out = self.run_it(DOMAIN)
        self.assertIn("listen 443 ssl", self.site.read_text())
        self.assertIn("--keep-until-expiring", self.calls("certbot")[0])
        self.assertIn("Fertig!", out)

    def test_without_certificate_it_says_so(self):
        (self.root / "kein-certbot").touch()
        for _ in range(2):
            out = self.run_it(DOMAIN)
            self.with_accounts(self.data(), 0)          # noch niemand, und das hält die Installation nicht auf
            self.assertIn("HTTPS ist noch nicht eingerichtet.", out)
            self.assertIn("Dann gib den Befehl noch einmal ein.", out)
            self.assertNotIn("sudo certbot", out)
            self.assertNotIn("Fertig!", out)
            self.assertIn("EINLADUNG", out)          # solange niemand einen Account hat, auch beim zweiten Mal
        (self.root / "kein-certbot").unlink()
        self.assertIn("Fertig!", self.run_it(DOMAIN))
        self.assertIn("listen 443 ssl", self.site.read_text())

    def test_another_domain_gets_its_own_file(self):
        self.run_it(DOMAIN)
        before = self.site.read_text()
        for other in ("andere.example.org", "example.org"):        # auch wenn die eine in der anderen steckt
            self.run_it(other)
            self.assertIn(f"server_name {other};", self.site.read_text())
            self.assertIn(other, self.calls("certbot")[0])
            self.assertEqual(before, Path(str(self.site) + ".vorher").read_text())
            before = self.site.read_text()

    def test_the_update_keeps_the_data_directory(self):
        mine = self.root / "platte/linotes"
        self.run_it(DOMAIN, str(mine))
        self.assertEqual(mine, self.data())
        self.run_it(DOMAIN)
        self.assertEqual(mine, self.data())
        self.assertFalse((self.root / "var/lib/linotes").exists())

    def test_a_data_directory_with_spaces(self):
        mine = self.root / "platte/meine notizen"
        for args in ((DOMAIN, str(mine)), (DOMAIN,)):
            self.run_it(*args)
            self.assertEqual(mine, self.data())
            unit = (self.root / "etc/systemd/system/linotes.service").read_text()
            for line in (f'RequiresMountsFor="{mine}"', f'Environment="LINOTES_DATA={mine}"', f'ReadWritePaths="{mine}"'):
                self.assertIn(line + "\n", unit)
        # so stand es bis 2.6 in der Datei
        file = self.root / "etc/systemd/system/linotes.service"
        file.write_text(unit.replace('"', ""))
        self.run_it(DOMAIN)
        self.assertEqual(mine, self.data())

    def test_a_path_systemd_would_misread_is_refused(self):
        for bad in ("relativ/pfad", "/platte/100%", "/platte/$HOME", '/platte/"x"', "/platte/a`b"):
            (self.root / "aufrufe").write_text("")
            done = subprocess.run(["bash", str(self.root / "quelle/install.sh"), DOMAIN, bad], capture_output=True, text=True, timeout=60,
                                  env={**os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}"})
            self.assertEqual(1, done.returncode, bad)
            self.assertIn("Datenverzeichnis", done.stdout)
            self.assertEqual([], self.calls("apt-get"))

    def test_an_expired_certificate_is_renewed(self):
        self.run_it(DOMAIN)
        pem = self.root / f"etc/letsencrypt/live/{DOMAIN}/fullchain.pem"
        pem.write_text("abgelaufen")
        (self.root / "kein-certbot").touch()
        out = self.run_it(DOMAIN)
        self.assertIn("Das HTTPS-Zertifikat ist abgelaufen.", out)
        self.assertNotIn("Fertig!", out)
        (self.root / "kein-certbot").unlink()
        self.assertIn("Fertig!", self.run_it(DOMAIN))
        self.assertEqual("gültig\n", pem.read_text())
        # ganz weg: nginx käme damit nicht hoch
        pem.unlink()
        self.assertIn("Fertig!", self.run_it(DOMAIN))
        self.assertTrue(pem.exists())

    def test_somebody_elses_certificate_is_left_alone(self):
        self.run_it(DOMAIN)
        own = self.root / "etc/eigenes.pem"
        own.write_text("abgelaufen")
        self.site.write_text(re.sub("ssl_certificate .*;", f"ssl_certificate {own};", self.site.read_text()))
        before = self.site.read_text()
        out = self.run_it(DOMAIN)
        self.assertEqual([], self.calls("certbot"))
        self.assertEqual(before, self.site.read_text())
        self.assertIn(str(own), out)
        self.assertNotIn("Fertig!", out)

    def test_backup_before_the_new_version_starts(self):
        self.run_it(DOMAIN)
        self.assertEqual([], self.calls("runuser"))
        self.run_it(DOMAIN)
        calls = (self.root / "aufrufe").read_text()
        self.assertIn("backup.sh vor-update-", calls)
        self.assertLess(calls.index("runuser "), calls.index("systemctl restart"))
        (self.root / "platte-voll").touch()
        (self.root / "aufrufe").write_text("")
        done = subprocess.run(["bash", str(self.root / "quelle/install.sh"), DOMAIN], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}"})
        self.assertEqual(1, done.returncode)
        self.assertIn("Die Sicherung vor dem Update ist fehlgeschlagen.", done.stdout)
        self.assertEqual([], self.calls("systemctl"))

    def test_the_backup_itself(self):
        """backup.sh mit dem echten Python: Name und Inhalt stimmen, auch mit Leerzeichen im Pfad."""
        import sqlite3
        import sys
        mine = self.root / "platte/meine notizen"
        self.run_it(DOMAIN, str(mine))
        (mine / "linotes.db").unlink()
        with sqlite3.connect(mine / "linotes.db") as db:
            db.execute("create table t as select 7 as n")
        db.close()
        python = self.root / "opt/linotes/venv/bin/python"
        python.unlink()
        python.symlink_to(sys.executable)
        for name in ([], ["vor-update-x"]):
            subprocess.run(["bash", str(self.root / "opt/linotes/backup.sh"), *name], check=True, timeout=60)
        kept = sorted(Path(f"{mine}-backup").glob("linotes-*.db"))
        self.assertEqual(2, len(kept))
        self.assertEqual("linotes-vor-update-x.db", kept[1].name)
        self.assertEqual([(7,)], sqlite3.connect(kept[1]).execute("select n from t").fetchall())

    def website(self, *args):
        """homepage/install-server.sh, wie es der Befehl der Website startet: laden, Prüfsumme, auspacken, install.sh."""
        script = (SERVER.parent / "homepage/install-server.sh").read_text()
        script = script.replace("/var/lib/", f"{self.root}/var/lib/")          # falls hier wieder ein fester Pfad hineinkommt
        version = re.search("^VERSION=(.*)$", script, re.M)[1]
        shop = self.root / "laden"
        if not shop.exists():
            shop.mkdir()
            package = shop / f"linotes-server-{version}.tar.gz"
            subprocess.run(["tar", "czf", str(package), "--transform", "s,^quelle,linotes-server,", "-C", str(self.root), "quelle"], check=True)
            total = subprocess.run(["sha256sum", package.name], cwd=shop, capture_output=True, text=True, check=True).stdout
            (shop / "SHA256SUMS").write_text(total)
            stub = self.root / "bin/curl"
            stub.write_text(f"""#!/bin/bash
case "${{@: -1}}" in
    https://lisoftware.de/linotes/download/*) cp "{shop}/$(basename "${{@: -1}}")" . ;;
    *) echo '{{"protocol":2}}' ;;
esac
""")
        done = subprocess.run(["bash", "-s", *args], input=script, capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}", "TMPDIR": str(self.root)})
        return done

    def test_the_command_of_the_website_keeps_the_data_directory(self):
        mine = self.root / "platte/meine notizen"
        done = self.website(DOMAIN, str(mine))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(mine, self.data())
        self.somebody_registers()
        (self.root / "aufrufe").write_text("")
        done = self.website(DOMAIN)                      # das Update, so wie es auf der Website steht
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(mine, self.data())
        self.assertFalse((self.root / "var/lib/linotes").exists())
        self.assertIn("backup.sh vor-update-", (self.root / "aufrufe").read_text())
        self.assertIn("auf dem neuen Stand", done.stdout)
        self.assertNotIn("EINLADUNG", done.stdout)

    def test_the_command_of_the_website_uses_the_usual_directory_at_first(self):
        done = self.website(DOMAIN)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(self.root / "var/lib/linotes", self.data())
        self.assertIn("„Neuen Account erstellen“", done.stdout)

    def with_accounts(self, data, count):
        import sqlite3
        data.mkdir(parents=True, exist_ok=True)
        (data / "linotes.db").unlink(missing_ok=True)
        with sqlite3.connect(data / "linotes.db") as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("create table users (id integer primary key)")
            db.executemany("insert into users values (?)", [(n + 1,) for n in range(count)])
        db.close()

    def halts(self, *args):
        before = {path: path.read_bytes() for path in self.root.glob("etc/**/*") if path.is_file()}
        (self.root / "aufrufe").write_text("")
        done = self.website(*args)
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("Angehalten, am Server ist nichts geändert:", done.stdout)
        self.assertNotIn("Fertig!", done.stdout)
        self.assertEqual([], [call for call in ("apt-get", "systemctl", "certbot", "nginx", "chown") if self.calls(call)])
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.glob("etc/**/*") if path.is_file()})
        return done.stdout

    def test_an_empty_server_is_not_brought_back(self):
        """HTTPS gab es hier schon, aber im Datenordner steht kein Account: Erst nachfragen, dann weiter."""
        mine, usual = self.root / "platte/linotes", self.root / "var/lib/linotes"
        self.assertEqual(0, self.website(DOMAIN).returncode)
        self.site.write_text(re.sub(r".*managed by Certbot\n", "", self.site.read_text()).replace("server {\n", "server {\n    listen 80;\n"))
        self.with_accounts(usual, 0)
        self.with_accounts(mine, 2)
        self.assertIn(f'-not -path "{usual}/*"', self.halts(DOMAIN))
        (usual / "linotes.db").unlink()                 # gar keine Datenbank: die Platte ist nicht angeschlossen
        self.halts(DOMAIN)
        typo = self.root / "platte/linotse"
        self.assertIn(str(typo), self.halts(DOMAIN, str(typo)))
        self.assertFalse(typo.exists())
        # beschädigt ist nicht leer: Der Ordner stimmt, also soll niemand einen anderen suchen
        broken = self.root / "platte/kaputt"
        broken.mkdir()
        (broken / "linotes.db").write_bytes(b"keine Datenbank" * 99)
        out = self.halts(DOMAIN, str(broken))
        self.assertIn("lässt sich nicht lesen", out)
        self.assertNotIn("sudo find", out)
        # mit dem richtigen Ordner geht es weiter, danach auch wieder ohne Angabe
        for args in ((DOMAIN, str(mine)), (DOMAIN,)):
            done = self.website(*args)
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            self.assertEqual(mine, self.data())
            self.assertIn("auf dem neuen Stand", done.stdout)
        self.assertIn("listen 443 ssl", self.site.read_text())
        # wirklich noch niemand da: nur mit „neu“, mit und ohne Ordner
        self.with_accounts(mine, 0)
        for args in ((DOMAIN, str(mine)), (DOMAIN,)):
            self.assertIn("Hatte hier noch nie jemand einen Account?", self.halts(*args))
            done = self.website(*args, "neu")
            self.assertEqual(0, done.returncode)
            self.assertIn("EINLADUNG", done.stdout)
            self.assertEqual(mine, self.data())

    def test_the_invitation_and_the_service_with_the_real_python(self):
        """Der Befehl der Website läuft in einem fremden Ordner. Der Einladungscode muss trotzdem kommen, und der Aufruf für weitere muss überall gehen."""
        import sqlite3
        for name, body in (("sudo", 'shift 2; cd / && exec "$@"'),
                           ("python3", '[ "$1" = - ] && exec /usr/bin/python3 "$@"; exec /usr/bin/python3 -m venv --without-pip --system-site-packages "$3"')):
            (self.root / "bin" / name).write_text(f'#!/bin/bash\necho "{name} $*" >> "{self.root}/aufrufe"\n{body}\n')
        (self.root / "bin/rsync").write_text('#!/bin/bash\nmkdir -p "${@: -1}"; cp -r "${@: -2:1}". "${@: -1}"\n')
        (self.root / "bin/rsync").chmod(0o755)
        script = self.root / "quelle/install.sh"
        script.write_text(re.sub(r'(?m)^"\$APP/venv/bin/pip".*\n', "", script.read_text()))
        mine = self.root / "platte/meine notizen"
        done = self.website(DOMAIN, str(mine))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        code = re.search(r"Erster Einladungscode: +(\S+)", done.stdout)[1]
        self.assertRegex(code, "^[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$")
        again = re.search(r"(?m)^  (sudo -u linotes env .*)$", done.stdout)[1]
        env = {**os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}"}
        second = subprocess.run(["bash", "-c", again], capture_output=True, text=True, timeout=30, env=env, cwd="/")
        self.assertEqual(0, second.returncode, second.stderr)
        db = sqlite3.connect(mine / "linotes.db")
        self.assertEqual({code, second.stdout.strip()}, {row[0] for row in db.execute("select code from invites")})
        db.close()
        # Der Dienst startet mit Daten und weigert sich ohne: dann ist die Platte nicht eingehängt, und er legt keine leeren an.
        app, python = self.root / "opt/linotes", self.root / "opt/linotes/venv/bin/python"
        (app / "linotes_server/app.py").write_text("def create_app(data): return data\n")          # ohne flask: hier geht es nur um wsgi.py
        start = lambda: subprocess.run([str(python), "-c", "import wsgi; print('läuft')"], cwd=app, capture_output=True, text=True, timeout=30,
                                       env={**os.environ, "LINOTES_DATA": str(mine)})
        self.assertEqual("läuft\n", start().stdout)
        mine.rename(self.root / "platte/ausgehängt")
        mine.mkdir()
        gone = start()
        self.assertEqual(1, gone.returncode)
        self.assertIn("linotes.db fehlt", gone.stderr)
        wrong = subprocess.run(["bash", "-c", again], capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual((1, ""), (wrong.returncode, wrong.stdout))
        self.assertEqual([], list(mine.iterdir()))

    def test_a_damaged_download_changes_nothing(self):
        self.assertEqual(0, self.website(DOMAIN).returncode)
        (self.root / "aufrufe").write_text("")
        sums = self.root / "laden/SHA256SUMS"
        sums.write_text("0" * 64 + sums.read_text()[64:])
        done = self.website(DOMAIN)
        self.assertEqual(1, done.returncode)
        self.assertIn("Prüfsumme stimmt nicht", done.stdout)
        self.assertEqual("", (self.root / "aufrufe").read_text().replace("id -u\n", ""))


if __name__ == "__main__":
    unittest.main()

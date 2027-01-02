"""Card 6a026563: what LiNotes says about itself is true – the packages it needs and the licences. No display needed.
  python3 tests/test_angaben.py"""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
read = lambda name: (ROOT / name).read_text(encoding="utf-8")          # noqa: E731
CODE = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "linux" / "linotes").rglob("*.py"))
# What the code loads or calls -> (package, name in the licence list)
LOADS = {"Gtk": ("gir1.2-gtk-4.0", "GTK 4"), "Gdk": ("gir1.2-gtk-4.0", "GTK 4"), "Adw": ("gir1.2-adw-1", "libadwaita"), "GdkPixbuf": ("gir1.2-gtk-4.0", "GdkPixbuf"),
         "Graphene": ("gir1.2-gtk-4.0", "Graphene"), "Pango": ("gir1.2-gtk-4.0", "Pango"), "PangoCairo": ("python3-gi-cairo", "Pango"),
         "Secret": ("gir1.2-secret-1", "libsecret"), "Gst": ("gir1.2-gstreamer-1.0", "GStreamer")}
CALLS = {'"playbin"': ("gstreamer1.0-plugins-base", "GStreamer"), "opusenc": ("gstreamer1.0-plugins-base", "GStreamer"), '"autoaudiosrc"': ("gstreamer1.0-plugins-good", "GStreamer"),
         '"pdftoppm"': ("poppler-utils", "poppler-utils"), "import cairo": ("python3-cairo", "pycairo")}


def test_packages_and_licences():
    packages = re.search(r'^PACKAGES="([^"]+)"', read("linux/install.sh"), re.M)[1]
    assert f"sudo apt install {packages}\n" in read("README.md"), "README und install.sh nennen andere Pakete"
    listed = json.loads(read("shared/lizenzen/lizenzen.json"))["ubuntu"]
    names = " ".join(entry["name"] for entry in listed)
    loaded = set(re.findall(r'require_version\("(\w+)"', CODE))
    assert len(loaded) >= 8 and not loaded - set(LOADS), f"neu, bitte eintragen: {loaded - set(LOADS)}"
    for package, licence in [*(LOADS[name] for name in loaded), *(found for call, found in CALLS.items() if call in CODE)]:
        assert package in packages.split(), f"{package} fehlt in install.sh"
        assert licence in names, f"{licence} fehlt im Rechtshinweis"
    assert all(entry["version"] and entry["license"] for entry in listed), "Angabe fehlt"


def test_install_names_what_is_missing():
    """With an empty home and a dpkg-query that misses one package: it is named, nothing is written."""
    with tempfile.TemporaryDirectory() as folder:
        home, tools = Path(folder, "home"), Path(folder, "bin")
        home.mkdir(), tools.mkdir()
        (tools / "dpkg-query").write_text('#!/bin/sh\nfor p; do :; done\n[ "$p" = gir1.2-secret-1 ] && exit 1\nprintf installed\n')
        for name in ("update-desktop-database", "gtk-update-icon-cache"):          # never the real session, whatever breaks here
            (tools / name).write_text("#!/bin/sh\nexit 0\n")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        result = subprocess.run(["sh", str(ROOT / "linux" / "install.sh")], capture_output=True, text=True,
                                env={"HOME": str(home), "PATH": f"{tools}:{os.environ['PATH']}"})
        assert result.returncode == 1 and "sudo apt install gir1.2-secret-1\n" in result.stderr, result
        assert not list(home.iterdir()), "etwas angelegt"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok  ", name)

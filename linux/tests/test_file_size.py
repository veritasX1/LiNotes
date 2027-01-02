"""Dateigrößen in der Sprache der App (Karte 14beb135)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from linotes import i18n  # noqa: E402


def main():
    sizes = (0, 566, 18125, 1.5 * 1024 * 1024, 3 * 1024 ** 3)
    for language, word, mark in (("de", "Bytes", ","), ("en", "bytes", "."), ("fr", "octets", ",")):
        i18n._language, i18n._catalog = language, None
        assert [i18n.file_size(size) for size in sizes] == [f"0 {word}", f"566 {word}", "18 KB", f"1{mark}5 MB", f"3072{mark}0 MB"], language
        assert [i18n.file_size(size, exact=True) for size in sizes] == [f"0 {word}", f"566 {word}", f"17{mark}7 KB", f"1{mark}5 MB", f"3{mark}0 GB"], language
    print("ok – Dateigrößen")


if __name__ == "__main__":
    main()

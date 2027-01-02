"""Schrift ist überall lesbar: mindestens 4,5 zu 1 (Karte 44438bfb). Rechnet mit den Farben aus style.css, ohne Fenster:
python3 tests/test_kontrast.py"""

import os
import re

CSS = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "linotes", "style.css"), encoding="utf-8").read()


def rgb(text):
    return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))


def light(color):
    parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in color]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first, second):
    low, high = sorted((light(first), light(second)))
    return (high + 0.05) / (low + 0.05)


def over(color, ground, opacity):
    return tuple(c * opacity + g * (1 - opacity) for c, g in zip(color, ground))


def value(block, name):
    return re.search(re.escape(name) + r":\s*([^;]+);", block).group(1)


def main():
    bright = CSS[CSS.index(":root {"):CSS.index("@media")]
    dark = CSS[CSS.index("@media"):CSS.index("}", CSS.index("@media"))]
    grounds = {"hell": (bright, [rgb("#ffffff"), rgb("#ebebeb")], (0, 0, 6 / 255), 0.8),     # libadwaita's text: 80 % black
               "dunkel": (dark, [rgb("#1e1e1e"), rgb("#2e2e32")], (1, 1, 1), 1)}
    assert contrast(rgb(value(bright, "--accent-fg-color")), rgb(value(bright, "--accent-bg-color"))) >= 4.5, "Schrift auf Gelb"
    for name, (block, backs, text, strength) in grounds.items():
        dim = float(value(block, "--dim-opacity").rstrip("%")) / 100
        for back in backs:
            assert contrast(over(text, back, strength * dim), back) >= 4.5, (name, "Nebentext", back)
            for color in ("--accent-color", "--linotes-red"):
                assert contrast(rgb(value(block, color)), back) >= 4.5, (name, color, back)
    # Nobody dims a text further by hand (0 and 1 hide and show).
    loose = [m for m in re.findall(r"(?<!dim-)opacity:\s*([\d.]+)", CSS) if float(m) not in (0, 1)]
    assert not loose, loose


if __name__ == "__main__":
    main()
    print("ok – Kontrast")

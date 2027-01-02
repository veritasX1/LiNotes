"""Eine Mausrad-Raste läuft weich an und aus (Karte cec00e2f). Kein Fenster: python3 tests/test_scroll_glide.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from linotes.smoothscroll import step  # noqa: E402

NOTCH = 91.0


def run(pictures, rate=60, notches=(0,)):
    value = speed = target = 0.0
    steps = []
    for number in range(pictures):
        if number in notches:
            target += NOTCH
        before = value
        value, speed = step(value, speed, target, 1 / rate)
        steps.append(value - before)
    return value, steps


def test_one_notch():
    value, steps = run(30)
    assert steps[0] < NOTCH * 0.06, "kein Ruck am Anfang"
    assert max(b - a for a, b in zip([0] + steps, steps)) < NOTCH * 0.06, "nie sprunghaft schneller"
    assert all(s >= 0 for s in steps) and value <= NOTCH, "nie über das Ziel hinaus"
    assert abs(value - NOTCH) < 0.5, "nach einer halben Sekunde da"
    assert sum(steps[:9]) > NOTCH / 2, "nicht träge"


def test_more_notches_keep_the_speed():
    value, steps = run(60, notches=(0, 5, 10, 15))
    assert max(abs(b - a) for a, b in zip(steps, steps[1:])) < NOTCH * 0.08, "auch beim Weiterdrehen kein Ruck"
    assert abs(value - 4 * NOTCH) < 0.5


def test_slow_pictures_land_in_the_same_place():
    assert abs(run(12, 20)[0] - run(36, 60)[0]) < 0.01


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)

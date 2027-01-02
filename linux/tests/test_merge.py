"""Zwei Fassungen zusammenführen: die gemeinsamen Fälle aus shared/konflikte (Karte bb77f3d7).
python3 tests/test_merge.py"""

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from linotes.merge import merge  # noqa: E402

CASES = json.load(open(os.path.join(HERE, "..", "..", "shared", "konflikte", "faelle.json"), encoding="utf-8"))["faelle"]


def test_cases():
    wrong = []
    for case in CASES:
        parts = [copy.deepcopy(case[key]) for key in ("ausgang", "meins", "deins")]
        got = merge(case["art"], *parts, "(Konflikt)")
        if got != (case["ergebnis"], case["kopie"]):
            wrong.append((case["name"], got))
        assert parts == [case[key] for key in ("ausgang", "meins", "deins")], "Eingabe verändert"
    assert not wrong, "\n".join(map(str, wrong))


def test_one_side_only():
    """Only one side changed: exactly that version, whatever it is."""
    for case in CASES:
        if case["ausgang"] is None:
            continue
        for side in ("meins", "deins"):
            mine, theirs = (case[side], case["ausgang"]) if side == "meins" else (case["ausgang"], case[side])
            assert merge(case["art"], case["ausgang"], mine, theirs, "(K)") == (case[side], False), (case["name"], side)


if __name__ == "__main__":
    test_cases()
    test_one_side_only()
    print(len(CASES), "Fälle gut")

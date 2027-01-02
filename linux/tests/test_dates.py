"""Daten so, wie jede Sprache sie schreibt (Karte 2ee50381). Kein Fenster: python3 tests/test_dates.py"""

import datetime
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from linotes import dates, i18n, model, plans  # noqa: E402

DAY = datetime.date(2026, 10, 5)


def test_written():
    assert [dates.full(DAY, x) for x in ("de", "en", "en-US", "fr")] == ["05.10.2026", "05/10/2026", "10/5/2026", "05/10/2026"]
    assert [dates.compact(DAY, x) for x in ("de", "en", "en-US", "fr")] == ["05.10.26", "05/10/26", "10/5/26", "05/10/26"]
    assert dates.compact(datetime.date(2009, 1, 2), "de") == "02.01.09"
    assert dates.stamp(datetime.datetime(2026, 10, 5, 7, 4), "en") == "05/10/2026 07:04"


def test_typed():
    for language in ("de", "en", "en-US", "fr"):
        assert dates.parse(" 5.10.2026 ", language) == DAY == dates.parse("05.10.26", language)
        assert dates.parse(dates.full(DAY, language), language) == DAY
        assert dates.parse(dates.compact(DAY, language), language) == DAY
    assert dates.parse("5/10/2026", "fr") == DAY == dates.parse("10/5/2026", "en-US") == dates.parse("5/10/2026", "en")
    for wrong in ("", "5.10.", "31.2.2026", "heute", "5/10.2026", "13/13/2026", "1.2.3.4"):
        assert dates.parse(wrong, "en") is None, wrong


def test_order_follows_the_region():
    """03/04 is the third of April except in America; label, writing and reading go together."""
    before, names = i18n._language, ("LC_ALL", "LC_TIME", "LANG")
    kept = {name: os.environ.pop(name, None) for name in names}
    day, label = datetime.date(2027, 4, 3), "Date (DD/MM/YYYY)"
    try:
        i18n._language = "en"
        for setting in ({"LANG": "en_GB.UTF-8"}, {"LANG": "de_DE.UTF-8"}, {"LANG": "C.UTF-8"}, {}, {"LANG": "en_US.UTF-8", "LC_TIME": "en_GB.UTF-8"}):
            os.environ.update(setting)
            assert (dates.full(day), dates.parse("03/04/2027"), plans.short_date(day), dates.hint(label)) == ("03/04/2027", day, "03/04", label), setting
            for name in setting: del os.environ[name]
        for setting in ({"LANG": "en_US.UTF-8"}, {"LANG": "de_DE.UTF-8", "LC_TIME": "en_US.UTF-8"}):
            os.environ.update(setting)
            assert (dates.full(day), dates.parse("4/3/2027"), plans.short_date(day), dates.hint(label)) == ("4/3/2027", day, "4/3", "Date (MM/DD/YYYY)"), setting
            for name in setting: del os.environ[name]
        os.environ["LANG"] = "en_US.UTF-8"; i18n._language = "fr"
        assert (dates.full(day), dates.parse("03/04/2027")) == ("03/04/2027", day)
    finally:
        i18n._language = before; os.environ.pop("LANG", None)
        os.environ.update({name: value for name, value in kept.items() if value is not None})


def test_used_everywhere():
    long_ago = datetime.datetime(2020, 10, 5, 12).timestamp()
    before, region = i18n._language, os.environ.get("LC_ALL")
    os.environ["LC_ALL"] = "de_DE.UTF-8"
    try:
        for language, short, full in (("de", "05.10.20", "05.10.2020"), ("en", "05/10/20", "05/10/2020"), ("fr", "05/10/20", "05/10/2020")):
            i18n._language = language
            assert (model.short_date(long_ago), model.moment_label(long_ago)) == (short, full)
            body = model.fill_template([{"t": "body", "x": "{{Datum}}"}], datetime.datetime(2020, 10, 5))
            assert body[0]["x"] == full
            plan = {"mode": "timeline", "tasks": [{"x": "A", "from": "2020-10-05", "to": "2020-10-05"}]}
            assert plans.text_rows(plan)[1][1:] == [full, full]
    finally:
        i18n._language = before
        os.environ.pop("LC_ALL") if region is None else os.environ.update(LC_ALL=region)


def test_no_fixed_german_format_is_left():
    left = [f"{path.name}: {line.strip()}" for path in (HERE.parent / "linotes").glob("*.py") if path.name not in ("dates.py", "plans.py")
            for line in path.read_text().splitlines() if re.search(r"%d\.%m", line)]
    assert not left, left


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)

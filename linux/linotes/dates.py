"""Dates as each language writes them (card 2ee50381): 05.10.2026 · 05/10/2026, in America 10/5/2026.
The twin of Android's Dates.kt; the short one (day and month) is plans.short_date."""

import datetime
import os
import re

from .i18n import language

PATTERN = {"de": "{0.day:02}.{0.month:02}.{0.year}", "en": "{0.day:02}/{0.month:02}/{0.year}", "en-US": "{0.month}/{0.day}/{0.year}",
           "fr": "{0.day:02}/{0.month:02}/{0.year}"}
# Where the month comes first in English. Everywhere else 03/04 is the third of April.
MONTH_FIRST = {"US", "PH", "PR", "GU", "VI", "AS", "MP", "UM"}


def region():
    """The country of the computer's date formats (GNOME: Region › Formats), or ""."""
    setting = next((os.environ[name] for name in ("LC_ALL", "LC_TIME", "LANG") if os.environ.get(name)), "")
    found = re.match(r"[a-z]{2,3}_([A-Z]{2})", setting)
    return found[1] if found else ""


def style():
    """The language, and for English the order of day and month: "en-US" has the month first."""
    return "en-US" if language() == "en" and region() in MONTH_FIRST else language()


def hint(text):
    """A label that names the order, as [parse] reads it: (DD/MM/YYYY) or (MM/DD/YYYY)."""
    return text.replace("DD/MM/", "MM/DD/") if style() == "en-US" else text


def full(day, lang=None):
    return PATTERN.get(lang or style(), PATTERN["de"]).format(day)


def compact(day, lang=None):
    """With two digits of the year, for lists."""
    return full(day, lang)[:-4] + f"{day.year % 100:02}"


def stamp(moment, lang=None):
    """Date and time; [moment]: a datetime or seconds."""
    if not isinstance(moment, datetime.datetime):
        moment = datetime.datetime.fromtimestamp(moment)
    return f"{full(moment, lang)} {moment:%H:%M}"


def parse(text, lang=None):
    """What somebody typed: with dots always the day first, with slashes as the language and the region have it. None: no date."""
    slashes = "/" in text
    try:
        first, second, year = (int(part) for part in text.strip().split("/" if slashes else "."))
        day, month = (second, first) if slashes and (lang or style()) == "en-US" else (first, second)
        return datetime.date(year + 2000 if year < 100 else year, month, day)
    except ValueError:
        return None

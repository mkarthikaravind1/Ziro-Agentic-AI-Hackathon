"""Canonical identity for a posting: normalised company + title + city.

Only known, explainable normalisations are applied (legal suffixes, city aliases,
punctuation, 'internship' -> 'intern'). Anything fuzzier is out of scope on purpose:
a missed duplicate is visible in the report, a wrong merge silently loses a role.
"""
import hashlib
import re

COMPANY_SUFFIXES = {"pvt", "private", "ltd", "limited", "llp", "inc", "incorporated", "corp", "corporation", "co"}
CITY_ALIASES = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "gurgaon": "gurugram",
    "new delhi": "delhi",
    "work from home": "remote",
    "wfh": "remote",
}


def _words(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).split()


def norm_company(s: str) -> str:
    words = _words(s)
    while len(words) > 1 and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def norm_title(s: str) -> str:
    return " ".join("intern" if w == "internship" else w for w in _words(s))


def norm_city(s: str) -> str:
    city = " ".join(_words(s))
    return CITY_ALIASES.get(city, city)


def canonical(company: str, title: str, location: str) -> tuple[str, dict, list[str]]:
    """Return (canonical_key, normalised parts, human-readable normalisation steps)."""
    normalised = {"company": norm_company(company), "title": norm_title(title), "city": norm_city(location)}
    steps = [
        f"{part} {raw!r} -> {normalised[part]!r}"
        for part, raw in (("company", company), ("title", title), ("city", location))
        if raw.strip().lower() != normalised[part]
    ]
    key = "|".join((normalised["company"], normalised["title"], normalised["city"]))
    return key, normalised, steps


def job_id_for(key: str) -> str:
    return "JOB-" + hashlib.sha1(key.encode()).hexdigest()[:10].upper()

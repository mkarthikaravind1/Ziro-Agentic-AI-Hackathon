"""Posting detail parser.

Reads schema.org JSON-LD and the visible HTML, cross-checks them, and returns one
Extracted value per field. A disagreement between the two is kept as a 'conflict'
rather than silently picking one.
"""
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Extracted


def _text(el) -> str | None:
    return el.get_text(" ", strip=True) if el else None


def _int(s) -> int | None:
    digits = re.sub(r"[^\d]", "", str(s)) if s is not None else ""
    return int(digits) if digits else None


def _jsonld(soup: BeautifulSoup) -> dict:
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            doc = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict) and doc.get("@type") == "JobPosting":
            return doc
    return {}


def _dig(d: dict, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _form(soup: BeautifulSoup, url: str) -> dict | None:
    form = soup.select_one("form#apply-form")
    if form is None:
        return None
    fields = []
    for el in form.select("input, select, textarea"):
        name = el.get("name")
        if not name:
            continue
        label_el = form.select_one(f'label[for="{el.get("id")}"]') if el.get("id") else None
        label = (_text(label_el) or name).rstrip(" *")
        fields.append({
            "name": name,
            "label": label,
            "type": el.get("type", "text") if el.name == "input" else el.name,
            "required": el.has_attr("required"),
            "options": [o["value"] for o in el.select("option") if o.get("value")] if el.name == "select" else None,
        })
    return {"action": urljoin(url, form.get("action", "")), "method": form.get("method", "get").lower(), "fields": fields}


def parse_detail(html: str, url: str) -> dict[str, Extracted]:
    soup = BeautifulSoup(html, "html.parser")
    ld = _jsonld(soup)
    out: dict[str, Extracted] = {}

    def put(field, ld_value=None, html_value=None, same=lambda a, b: a == b):
        has_ld, has_html = ld_value not in (None, "", []), html_value not in (None, "", [])
        if has_ld and has_html and not same(ld_value, html_value):
            out[field] = Extracted(field, ld_value, "jsonld+html", url, "conflict",
                                   f"JSON-LD says {ld_value!r}, page says {html_value!r}")
        elif has_ld or has_html:
            method = "jsonld+html" if has_ld and has_html else ("jsonld" if has_ld else "html")
            out[field] = Extracted(field, ld_value if has_ld else html_value, method, url)
        else:
            out[field] = Extracted(field, None, "jsonld+html", url, "missing", "not found on page")

    loc_text = _text(soup.select_one("#job .location")) or ""
    loc_html, mode_html = (re.match(r"^(.*?)\s*\((.*)\)$", loc_text) or re.match(r"^(.*)()$", loc_text)).groups()
    norm = lambda s: " ".join(str(s).split()).lower()

    put("title", ld.get("title"), _text(soup.select_one("#job .job-title")), lambda a, b: norm(a) == norm(b))
    put("company", _dig(ld, "hiringOrganization", "name"), _text(soup.select_one("#job .company")),
        lambda a, b: norm(a) == norm(b))
    put("location", _dig(ld, "jobLocation", "address", "addressLocality"), loc_html or None,
        lambda a, b: norm(a) == norm(b))
    put("work_mode", None, mode_html or None)
    put("stipend_monthly", _int(_dig(ld, "baseSalary", "value", "value")),
        _int((soup.select_one("#job .stipend") or {}).get("data-amount")))
    put("stipend_currency", _dig(ld, "baseSalary", "currency"), None)
    put("duration_months", None, _int(_text(soup.select_one("#job .duration"))))
    put("posted_on", ld.get("datePosted"), (soup.select_one("#job .posted") or {}).get("data-date"))
    put("apply_by", ld.get("validThrough"), (soup.select_one("#job .deadline") or {}).get("data-date"))
    ld_skills = [s.strip() for s in (ld.get("skills") or "").split(",") if s.strip()]
    put("skills_required", ld_skills, [_text(li) for li in soup.select("#job .skills-required li")],
        lambda a, b: {norm(x) for x in a} == {norm(x) for x in b})
    put("description", ld.get("description"), _text(soup.select_one("#job .description")),
        lambda a, b: norm(a) == norm(b))

    # Optional section: absence is a valid answer, not missing data.
    nice = [_text(li) for li in soup.select("#job .skills-nice li")]
    out["skills_nice"] = Extracted("skills_nice", nice, "html", url,
                                   note=None if nice else "section not present on page")

    form = _form(soup, url)
    closed = soup.select_one("#apply .status.closed") is not None
    if form is None and not closed:
        out["is_open"] = Extracted("is_open", None, "html", url, "missing", "no application form and no closed notice")
    else:
        out["is_open"] = Extracted("is_open", form is not None, "html", url,
                                   note=_text(soup.select_one("#apply .status.closed")) if closed else None)
    out["application_form"] = Extracted("application_form", form, "html", url,
                                        note=None if form else "no form on page")
    return out

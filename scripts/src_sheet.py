"""Faculty submissions: anything the databases miss (Arabic local journals, books, chapters).

Reads a CSV from a published Google Sheet (e.g. the responses sheet of a Google Form) and/or the
file data/submissions.csv in this repository. Column names are matched loosely, so the questions
in the form can be worded freely as long as they contain the key word (Title, Authors, CUA authors,
College, Journal, Year, Volume, Issue, Pages, DOI, Link, Language, Abstract, Type, Approved).
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from common import Http, date_parts, log, new_record, norm_doi, person, short_hash, split_name

COLUMNS = [  # (field, words that identify the column) - first match wins, order matters
    ("approved", ["approved", "approve", "verified"]),
    ("home_authors", ["cua author", "university author", "our author", "faculty author"]),
    ("authors", ["author"]),
    ("college", ["college", "department"]),
    ("title", ["title"]),
    ("journal", ["journal", "publisher", "source", "book", "conference"]),
    ("year", ["year", "date"]),
    ("volume", ["volume"]), ("issue", ["issue", "number"]), ("pages", ["page"]),
    ("doi", ["doi"]), ("url", ["link", "url"]), ("language", ["language"]),
    ("abstract", ["abstract", "summary"]), ("type", ["type"]),
]
TYPE_WORDS = {"chapter": "book-chapter", "book": "book", "conference": "conference-paper", "review": "review",
              "thesis": "thesis", "report": "report", "preprint": "preprint"}
LANG_WORDS = {"arab": "ar", "عرب": "ar", "english": "en", "french": "fr", "fran": "fr"}


def _map_header(headers: list[str]) -> dict[str, str]:
    mapping = {}
    for h in headers:
        low = h.lower()
        if "timestamp" in low or "email" in low:
            continue
        for field, words in COLUMNS:
            if field not in mapping.values() and any(w in low for w in words):
                mapping[h] = field
                break
    return mapping


def _names(s: str) -> list[str]:
    """Names separated by ; , newline, 'and' or the Arabic comma."""
    return [n.strip() for n in re.split(r";|\n|,|\band\b|،|\sو\s", s or "") if n.strip()]


def parse(text: str, require_approval: bool) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return []
    m = _map_header(list(rows[0].keys()))
    out = []
    for row in rows:
        r = {f: (row.get(h) or "").strip() for h, f in m.items()}
        if not r.get("title"):
            continue
        if require_approval and r.get("approved", "").lower() not in ("yes", "y", "true", "approved", "نعم", "1"):
            continue
        rec = new_record("Faculty submission")
        rec["title"] = r["title"]
        rec["doi"] = norm_doi(r.get("doi") or r.get("url"))
        home = set(n.lower() for n in _names(r.get("home_authors", "")))
        for n in _names(r.get("authors", "")) or _names(r.get("home_authors", "")):
            fam, giv = split_name(n)
            p = person(giv, fam)
            p["home"] = n.lower() in home or not home
            rec["authors"].append(p)
        rec["journal"] = r.get("journal", "")
        y = re.search(r"(19|20)\d\d", r.get("year", ""))
        rec["pub_date"] = date_parts(y.group(0)) if y else None
        rec["volume"], rec["issue"], rec["pages"] = r.get("volume", ""), r.get("issue", ""), r.get("pages", "")
        rec["url"] = r.get("url", "") or (f"https://doi.org/{rec['doi']}" if rec["doi"] else "")
        low_lang = r.get("language", "").lower()
        rec["language"] = next((v for k, v in LANG_WORDS.items() if k in low_lang), "")
        if r.get("abstract"):
            rec["abstract"] = [{"label": "", "html": r["abstract"].replace("&", "&amp;").replace("<", "&lt;"),
                                "text": r["abstract"]}]
        low_type = r.get("type", "").lower()
        rec["type"] = next((v for k, v in TYPE_WORDS.items() if k in low_type), "article")
        rec["college_hint"] = [r["college"]] if r.get("college") else []
        rec["sheet_id"] = short_hash(rec["title"].lower() + (rec["doi"] or ""))
        out.append(rec)
    return out


def harvest(http: Http | None, csv_url: str, local: Path, require_approval: bool) -> list[dict]:
    out = []
    if local.exists():
        out += parse(local.read_text(encoding="utf-8-sig"), require_approval=False)  # repo file = already vetted
    if csv_url and http:
        r = http.get(csv_url)
        r.encoding = "utf-8"
        out += parse(r.text, require_approval)
    log(f"Faculty submissions: {len(out)} entries")
    return out

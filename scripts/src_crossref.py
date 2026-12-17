"""Crossref: catches newly registered DOIs that name the university in an author affiliation.

Crossref's affiliation search is fuzzy and ranked by relevance, so every result is checked
author by author against the university's name pattern before it is kept.
"""
from __future__ import annotations

import datetime as dt

from common import (Http, TYPE_MAP, date_parts, inline_html_from_markup, log, new_record, norm_doi, person,
                    strip_tags)

API = "https://api.crossref.org/works"
SELECT = ("DOI,title,author,container-title,short-container-title,volume,issue,page,published,issued,type,"
          "abstract,URL,publisher,ISSN,subject,is-referenced-by-count,license")


def _date(item: dict) -> dict | None:
    for k in ("published", "issued"):
        parts = ((item.get(k) or {}).get("date-parts") or [[None]])[0]
        if parts and parts[0]:
            return date_parts(*(list(parts) + [0, 0])[:3])
    return None


def to_record(item: dict) -> dict:
    rec = new_record("Crossref")
    rec["doi"] = norm_doi(item.get("DOI"))
    rec["title"] = strip_tags(" ".join(item.get("title") or []))
    rec["title_html"] = inline_html_from_markup(" ".join(item.get("title") or []))
    if item.get("abstract"):
        h = inline_html_from_markup(item["abstract"])
        rec["abstract"] = [{"label": "", "html": h, "text": strip_tags(item["abstract"])}]
    for a in item.get("author") or []:
        affs = [x.get("name", "") for x in a.get("affiliation") or []]
        rec["authors"].append(person(a.get("given", ""), a.get("family", ""), affs, a.get("ORCID", ""),
                                     collective=a.get("name", "") if not a.get("family") else ""))
    ct = item.get("container-title") or []
    rec["journal"] = ct[-1] if item.get("type") == "book-chapter" and ct else (ct[0] if ct else "")
    rec["journal_abbr"] = (item.get("short-container-title") or [""])[0]
    rec["publisher"] = item.get("publisher", "")
    rec["issn"] = (item.get("ISSN") or [""])[0]
    rec["volume"], rec["issue"], rec["pages"] = item.get("volume", ""), item.get("issue", ""), item.get("page", "")
    rec["pub_date"] = _date(item)
    rec["type"] = TYPE_MAP.get(item.get("type", ""), "other")
    rec["keywords"] = list(item.get("subject") or [])[:6]
    rec["cited_by"] = item.get("is-referenced-by-count")
    rec["url"] = item.get("URL") or (f"https://doi.org/{rec['doi']}" if rec["doi"] else "")
    lic = item.get("license") or []
    rec["license"] = lic[0].get("URL", "") if lic else ""
    return rec


def harvest(http: Http, names: list[str], pattern, days: int, rows: int = 400) -> list[dict]:
    """Recently indexed works whose author affiliations name the university (verified per author)."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    out, seen = [], set()
    for name in names:
        params = {"query.affiliation": name, "filter": f"from-index-date:{since}", "rows": rows,
                  "select": SELECT, "mailto": http.email}
        items = http.get(API, params).json()["message"]["items"]
        for it in items:
            doi = norm_doi(it.get("DOI"))
            if not doi or doi in seen:
                continue
            affs = [x.get("name", "") for a in it.get("author") or [] for x in a.get("affiliation") or []]
            if any(pattern.search(s) for s in affs):
                seen.add(doi)
                out.append(to_record(it))
    log(f"Crossref: {len(out)} recently registered works with a verified university affiliation")
    return out


def by_doi(http: Http, doi: str) -> dict | None:
    try:
        r = http.get(f"{API}/{doi}", {"mailto": http.email})
    except Exception:
        return None
    return to_record(r.json()["message"])

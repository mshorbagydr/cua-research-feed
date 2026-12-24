"""OpenAlex: every work linked to the university, plus DOI look-ups to complete ORCID and sheet entries.

Needs a free API key (https://openalex.org/settings/api) in the OPENALEX_API_KEY secret.
A nightly run costs well under one cent of the $1 free daily allowance.
"""
from __future__ import annotations

from common import (Http, TYPE_MAP, iso_to_parts, log, new_record, norm_doi, person, split_name, strip_tags)

API = "https://api.openalex.org/works"
FIELDS = ("id,doi,display_name,title,publication_date,language,type,authorships,biblio,ids,primary_location,"
          "primary_topic,keywords,cited_by_count,open_access,citation_normalized_percentile,is_retracted,abstract_inverted_index,best_oa_location")


def abstract_from_index(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = []
    for word, places in inv.items():
        for p in places:
            pos.append((p, word))
    return " ".join(w for _, w in sorted(pos))


def to_record(w: dict, inst_id: str) -> dict:
    rec = new_record("OpenAlex")
    rec["openalex"] = (w.get("id") or "").rsplit("/", 1)[-1]
    rec["doi"] = norm_doi(w.get("doi"))
    ids = w.get("ids") or {}
    rec["pmid"] = (ids.get("pmid") or "").rsplit("/", 1)[-1]
    pmcid = (ids.get("pmcid") or "").rsplit("/", 1)[-1]
    rec["pmcid"] = pmcid if pmcid.upper().startswith("PMC") else (f"PMC{pmcid}" if pmcid else "")
    rec["title"] = strip_tags(w.get("display_name") or w.get("title") or "")
    rec["title_html"] = ""
    text = abstract_from_index(w.get("abstract_inverted_index"))
    if text:
        rec["abstract"] = [{"label": "", "html": text.replace("&", "&amp;").replace("<", "&lt;"), "text": text}]
    for a in w.get("authorships") or []:
        raw = a.get("raw_author_name") or (a.get("author") or {}).get("display_name") or ""
        family, given = split_name(raw)
        p = person(given, family, a.get("raw_affiliation_strings") or [],
                   (a.get("author") or {}).get("orcid") or "")
        p["inst_home"] = any((i.get("id") or "").endswith(inst_id) for i in a.get("institutions") or [])
        rec["authors"].append(p)
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    rec["journal"] = src.get("display_name") or loc.get("raw_source_name") or ""
    rec["issn"] = src.get("issn_l") or ""
    rec["publisher"] = src.get("host_organization_name") or ""
    b = {k: ("" if str(v) in ("0", "None", "null") else str(v)) for k, v in (w.get("biblio") or {}).items() if v}
    rec["volume"], rec["issue"] = b.get("volume", ""), b.get("issue", "")
    fp, lp = b.get("first_page", ""), b.get("last_page", "")
    rec["pages"] = f"{fp}-{lp}" if fp and lp and fp != lp else fp
    rec["pub_date"] = iso_to_parts(w.get("publication_date"))
    if rec["pub_date"] and (w.get("publication_date") or "").endswith("-01-01"):
        rec["pub_date"] = {**rec["pub_date"], "month": 0, "day": 0}  # 1 January is usually a year-only placeholder
    rec["type"] = TYPE_MAP.get(w.get("type") or "", "other")
    rec["language"] = w.get("language") or ""
    t = w.get("primary_topic") or {}
    if t:
        rec["topic"] = {"name": t.get("display_name", ""), "field": (t.get("field") or {}).get("display_name", ""),
                        "subfield": (t.get("subfield") or {}).get("display_name", "")}
    rec["keywords"] = [k.get("display_name", "") for k in (w.get("keywords") or [])][:8]
    rec["cited_by"] = w.get("cited_by_count")
    # Among the 10% most cited works of the same field, type and year, worldwide
    rec["top10"] = bool((w.get("citation_normalized_percentile") or {}).get("is_in_top_10_percent"))
    rec["retracted"] = bool(w.get("is_retracted"))
    oa = w.get("open_access") or {}
    rec["oa_url"] = oa.get("oa_url") or ""
    rec["license"] = (w.get("best_oa_location") or {}).get("license") or loc.get("license") or ""
    rec["url"] = loc.get("landing_page_url") or (f"https://doi.org/{rec['doi']}" if rec["doi"] else w.get("id", ""))
    return rec


def _pages(http: Http, params: dict, api_key: str):
    cursor = "*"
    while cursor:
        r = http.get(API, {**params, "per_page": 200, "cursor": cursor, "select": FIELDS, "api_key": api_key})
        data = r.json()
        yield from data.get("results", [])
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not data.get("results"):
            break


def harvest(http: Http, inst_id: str, raw_names: list[str], api_key: str) -> list[dict]:
    """All works linked to the institution, plus works whose raw affiliation text names it but were not linked."""
    seen, out = set(), []
    for w in _pages(http, {"filter": f"institutions.id:{inst_id}"}, api_key):
        seen.add(w["id"])
        out.append(to_record(w, inst_id))
    linked = len(out)
    names = "|".join(f'"{n}"' for n in raw_names)
    for w in _pages(http, {"filter": f"raw_affiliation_strings.search:{names},institutions.id:!{inst_id}"}, api_key):
        if w["id"] not in seen:
            out.append(to_record(w, inst_id))
    log(f"OpenAlex: {linked} works linked to the university, {len(out) - linked} more found by affiliation text")
    return out


def by_dois(http: Http, dois: list[str], inst_id: str, api_key: str) -> dict[str, dict]:
    """Full records for a list of DOIs (100 per call)."""
    found = {}
    for i in range(0, len(dois), 100):
        chunk = "|".join(dois[i:i + 100])
        r = http.get(API, {"filter": f"doi:{chunk}", "per_page": 100, "select": FIELDS, "api_key": api_key})
        for w in r.json().get("results", []):
            rec = to_record(w, inst_id)
            if rec["doi"]:
                found[rec["doi"]] = rec
    return found

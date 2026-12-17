"""ORCID: finds people who list the university as an employer, then collects the works on their profiles.

Only works published while the person was employed at the university count (plus one year after,
for publication lag). This catches Arabic papers, books and local journals that no index covers.
"""
from __future__ import annotations

import datetime as dt

from common import Http, TYPE_MAP, date_parts, log, new_record, norm_doi, person

API = "https://pub.orcid.org/v3.0"
JSON = {"Accept": "application/json"}


def _v(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def find_people(http: Http, ror: str, names: list[str]) -> dict[str, dict]:
    parts = [f'ror-org-id:"{ror}"'] + [f'affiliation-org-name:"{n}"' for n in names]
    q = " OR ".join(parts)
    people, start = {}, 0
    while True:
        r = http.get(f"{API}/expanded-search/", {"q": q, "start": start, "rows": 200}, headers=JSON).json()
        rows = r.get("expanded-result") or []
        for p in rows:
            people[p["orcid-id"]] = {"given": p.get("given-names") or "", "family": p.get("family-names") or ""}
        start += len(rows)
        if not rows or start >= int(r.get("num-found") or 0):
            break
    return people


def employment_windows(http: Http, orcid: str, pattern, ror: str) -> tuple[list[list[int]], str]:
    """[[start_year, end_year], ...] for employments at the university, and a department/college name."""
    data = http.get(f"{API}/{orcid}/employments", headers=JSON).json()
    windows, college = [], ""
    for g in data.get("affiliation-group") or []:
        for s in g.get("summaries") or []:
            e = s.get("employment-summary") or {}
            org = e.get("organization") or {}
            dis = _v(org, "disambiguated-organization", "disambiguated-organization-identifier") or ""
            if not (pattern.search(org.get("name") or "") or ror.rsplit("/", 1)[-1] in dis):
                continue
            start = _v(e, "start-date", "year", "value")
            end = _v(e, "end-date", "year", "value")
            windows.append([int(start) if start else 1900, int(end) if end else 9999])
            dept = e.get("department-name") or ""
            if dept and not college:
                college = dept
    return windows, college


def works(http: Http, orcid: str, info: dict) -> list[dict]:
    data = http.get(f"{API}/{orcid}/works", headers=JSON).json()
    out = []
    for g in data.get("group") or []:
        s = (g.get("work-summary") or [{}])[0]
        title = _v(s, "title", "title", "value") or ""
        if not title:
            continue
        year = _v(s, "publication-date", "year", "value")
        if not year:
            continue
        y = int(year)
        if not any(a <= y <= b + 1 for a, b in info["windows"]):
            continue
        typ = TYPE_MAP.get(s.get("type") or "", "other")
        if typ == "skip":
            continue
        rec = new_record("ORCID")
        rec["orcid_put"] = f"{orcid}:{s.get('put-code')}"
        rec["title"] = title.strip()
        for ext in _v(s, "external-ids", "external-id") or []:
            t = (ext.get("external-id-type") or "").lower()
            val = _v(ext, "external-id-normalized", "value") or ext.get("external-id-value") or ""
            if t == "doi" and not rec["doi"]:
                rec["doi"] = norm_doi(val)
            elif t == "pmid" and not rec["pmid"]:
                rec["pmid"] = val.strip()
        rec["journal"] = _v(s, "journal-title", "value") or ""
        rec["pub_date"] = date_parts(year, _v(s, "publication-date", "month", "value"),
                                     _v(s, "publication-date", "day", "value"))
        rec["type"] = typ
        rec["url"] = _v(s, "url", "value") or (f"https://doi.org/{rec['doi']}" if rec["doi"] else
                                                f"https://orcid.org/{orcid}")
        me = person(info["given"], info["family"], [], orcid)
        me["home"] = True
        rec["authors"] = [me]
        rec["college_hint"] = [info["college"]] if info.get("college") else []
        out.append(rec)
    return out


def harvest(http: Http, ror: str, names: list[str], pattern, cache: dict, cfg: dict) -> list[dict]:
    """cache: {orcid: {given, family, windows, college, checked}} kept in data/cache between runs."""
    today = dt.date.today()
    found = find_people(http, ror, names)
    overrides = {o["orcid"]: o for o in (cfg.get("include") or []) if o.get("orcid")}
    excluded = set(cfg.get("exclude") or [])
    for oid in overrides:
        found.setdefault(oid, {"given": "", "family": ""})
    recheck_days = int(cfg.get("recheck_days", 7))
    checked = 0
    for oid, names_ in found.items():
        c = cache.get(oid)
        stale = not c or (today - dt.date.fromisoformat(c["checked"])).days >= recheck_days
        if stale:
            try:
                windows, college = employment_windows(http, oid, pattern, ror)
            except Exception:
                continue
            cache[oid] = {**names_, "windows": windows, "college": college, "checked": today.isoformat()}
            checked += 1
        o = overrides.get(oid)
        if o:  # manual settings in config.yml win
            if o.get("since"):
                cache[oid]["windows"] = [[int(o["since"]), int(o.get("until") or 9999)]]
            if o.get("college"):
                cache[oid]["college"] = o["college"]
    staff = {k: v for k, v in cache.items() if v.get("windows") and k in found and k not in excluded}
    out = []
    for oid, info in staff.items():
        try:
            out += works(http, oid, info)
        except Exception:
            continue
    log(f"ORCID: {len(found)} profiles mention the university, {len(staff)} list it as employer "
        f"({checked} re-checked); {len(out)} works from their time at the university")
    return out

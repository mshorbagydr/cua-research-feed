"""Numbers behind the Rankings page: colleges and university authors, for each period.

Only measures that the sources report reliably are used. Each paper counts once per person and once per
college, second copies of the same paper (another DOI, a preprint) are counted together, and retracted
papers are left out. Everything is worked out here, so the page itself only sorts and draws.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from common import fold

NOT_STATED = "College not stated"
MIN_CITES = 10  # "highly cited" also needs this many: in a new field-year, one citation can reach the top 10%
MIN_PAPERS = 5  # averages and shares need at least this many papers, or one paper could top the list

MEASURES = [
    {"id": "papers", "label": "Publications", "unit": "",
     "about": "Works listed on this site. Copies of the same work are counted once."},
    {"id": "cites", "label": "Citations", "unit": "",
     "about": "Times those works have been cited, from OpenAlex and Crossref (the higher of the two)."},
    {"id": "h", "label": "h-index", "unit": "",
     "about": "The largest number h for which h of the works have at least h citations each. Only works on this "
              "site count, so an author's career h-index elsewhere can be higher."},
    {"id": "top10", "label": "Highly cited", "unit": "",
     "about": "Works that OpenAlex places among the 10% most cited in the world for their field, type and year, "
              f"with at least {MIN_CITES} citations. It allows for fields being cited at different rates."},
    {"id": "cpp", "label": "Citations per paper", "unit": "",
     "about": f"Average citations per work, for those with at least {MIN_PAPERS} works whose citations are tracked."},
    {"id": "oa", "label": "Free full text", "unit": "%",
     "about": f"Share of works anyone can read for free, for those with at least {MIN_PAPERS} works that can be checked."},
    {"id": "lead", "label": "First author", "unit": "",
     "about": "Works whose first-named author is the person (or, for a college, one of its authors)."},
]


def h_index(cites: list[int]) -> int:
    return sum(c >= i for i, c in enumerate(sorted(cites, reverse=True), 1))


def works(recs: list[dict]) -> list[dict]:
    """One entry per distinct work: copies share a title and at least one university author."""
    by_title: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        if r.get("retracted") or re.match(r"\W*(retracted|retraction)\b", r["title"], re.I):
            continue
        listed = r["authors"] + r["investigators"]
        first = r["authors"][0] if r["authors"] else {}
        # An ORCID entry on its own names only the person whose profile it is, not the author order.
        order_known = r["sources"] != ["ORCID"]
        w = {"people": {a["pid"] for a in listed if a.get("home") and a.get("pid")},
             "colleges": set(r["college_list"]) - {NOT_STATED}, "year": int(r["year"] or 0),
             "cites": r["cited_by"] if isinstance(r.get("cited_by"), int) else None,
             "top10": bool(r.get("top10")), "oa": bool(r["open_access"]) if order_known or r["open_access"] else None,
             "lead": {first["pid"]} if order_known and first.get("home") and first.get("pid") else set()}
        t = re.sub(r"\W+", "", fold(r["title"]))
        twin = next((x for x in by_title[t] if x["people"] & w["people"]), None)
        if not twin:
            by_title[t].append(w)
            continue
        for k in ("people", "colleges", "lead"):
            twin[k] |= w[k]
        twin["year"] = min(y for y in (twin["year"], w["year"], 9999) if y) % 9999
        twin["cites"] = max((c for c in (twin["cites"], w["cites"]) if c is not None), default=None)
        twin["oa"] = None if twin["oa"] is None and w["oa"] is None else bool(twin["oa"] or w["oa"])
        twin["top10"] |= w["top10"]
    out = [w for ws in by_title.values() for w in ws]
    for w in out:
        w["top10"] = w["top10"] and (w["cites"] or 0) >= MIN_CITES
    return out


def measure(ws: list[dict], lead_ids: set) -> dict:
    tracked = [w["cites"] for w in ws if w["cites"] is not None]
    known = [w["oa"] for w in ws if w["oa"] is not None]
    return {"papers": len(ws), "cites": sum(tracked), "h": h_index(tracked), "top10": sum(w["top10"] for w in ws),
            "cpp": round(sum(tracked) / len(tracked), 1) if len(tracked) >= MIN_PAPERS else None,
            "oa": round(100 * sum(known) / len(known)) if len(known) >= MIN_PAPERS else None,
            "lead": sum(bool(w["lead"] & lead_ids) for w in ws)}


def compute(recs: list[dict], people: dict, person_college: dict, colleges: list[str], year: int) -> dict:
    ws = works(recs)
    periods = [("all", "All years", 0), ("5y", f"Last 5 years ({year - 4}–{year})", year - 4),
               ("1y", f"This year ({year})", year)]
    members = defaultdict(set)
    for pid, c in person_college.items():
        members[c].add(pid)
    out = {"measures": MEASURES, "periods": [{"id": i, "label": label} for i, label, _ in periods],
           "min_papers": MIN_PAPERS, "colleges": [], "authors": [], "totals": {}}
    per = {i: [w for w in ws if w["year"] >= since] for i, _, since in periods}
    for i, sel in per.items():
        out["totals"][i] = {**measure(sel, set(people)), "authors": len(set().union(*[w["people"] for w in sel])),
                            "tracked": sum(w["cites"] is not None for w in sel),
                            "no_college": sum(not w["colleges"] for w in sel)}
    for c in colleges:
        m = {}
        for i, sel in per.items():
            mine = [w for w in sel if c in w["colleges"]]
            if mine:
                m[i] = {**measure(mine, members[c]), "authors": len(members[c] & set().union(*[w["people"] for w in mine]))}
        if m:
            out["colleges"].append({"name": c, "m": m})
    for pid, p in people.items():
        m = {i: measure(mine, {pid}) for i, sel in per.items() if (mine := [w for w in sel if pid in w["people"]])}
        if m:
            out["authors"].append({"id": pid, "name": p["name"], "college": person_college.get(pid, ""), "m": m})
    out["authors"].sort(key=lambda a: (-a["m"]["all"]["papers"], -a["m"]["all"]["cites"], a["name"]))
    return out


def colleges_of_people(recs: list[dict], own, profile_college: dict) -> dict:
    """{pid: college}. The college each person signs with most often; `own(author)` reads it from that
    author's affiliation. A paper by a single university author also says which college they are in."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for r in recs:
        home = [a for a in r["authors"] + r["investigators"] if a.get("home") and a.get("pid")]
        for a in home:
            mine = own(a)
            if mine:
                for c in mine:
                    votes[a["pid"]][c] += 3
            elif len({x["pid"] for x in home}) == 1 and len(r["college_list"]) == 1:
                votes[a["pid"]][r["college_list"][0]] += 2
    for pid, cols in profile_college.items():
        for c in cols:
            votes[pid][c] += 2
    out = {}
    for pid, v in votes.items():
        v.pop(NOT_STATED, None)
        if v:
            out[pid] = min(v, key=lambda c: (-v[c], c))
    return out

"""Recognise university authors in each source record, then merge records of the same work.

The same paper can arrive from PubMed, OpenAlex, Crossref, ORCID and the faculty sheet. Records are
grouped when they share a DOI, PMID, OpenAlex ID or the same title and year, and each field is taken
from the most reliable source that has it.
"""
from __future__ import annotations

import html
import re

from common import detect_lang, iso_to_parts, known_date, name_key, norm_doi, person, title_key

PRIORITY = ["PubMed", "Crossref", "OpenAlex", "Faculty submission", "ORCID"]
COLLEGE_EN = re.compile(r"\b(College|Collage|Faculty|School)\s+of\s+([A-Z][A-Za-z&,\- ]*?[A-Za-z])(?=\s*(?:,|;|$|\(|-|–))")
COLLEGE_AR = re.compile(r"كلية\s+([^\s،,؛;\-]+(?:\s+(?!جامعة)[^\s،,؛;\-]+){0,2})")


def _rank(rec: dict) -> int:
    return PRIORITY.index(rec["source"]) if rec["source"] in PRIORITY else len(PRIORITY)


def find_colleges(segment: str, ar_map: dict[str, str]) -> list[str]:
    out = []
    for m in COLLEGE_EN.finditer(segment):
        out.append(f"College of {m.group(2).strip()}")
    for m in COLLEGE_AR.finditer(segment):
        phrase = m.group(1).strip()
        hit = next((en for ar, en in ar_map.items() if phrase.startswith(ar)), None)
        out.append(hit or f"كلية {phrase}")
    return out


def _link_holds(p: dict, confirm: re.Pattern | None) -> bool:
    """OpenAlex's own institution link. It is right far more often than the strict name pattern
    (it catches spellings like "City Unviersity Ajman"), but now and then it links a different
    institution (e.g. "CUCA" in Brazil). With `confirm`, the link only counts when the author's
    affiliation text is blank or at least hints at the university."""
    if not p.get("inst_home"):
        return False
    affs = p.get("affiliations") or []
    return confirm is None or not affs or any(confirm.search(a) for a in affs)


def mark_university(rec: dict, pattern: re.Pattern, ar_map: dict[str, str],
                    confirm: re.Pattern | None = None, college_res: list | None = None) -> bool:
    """Flag authors affiliated with the university. Returns True if the record belongs to the feed."""
    colleges = list(rec.get("college_hint") or [])
    texts = list(rec.get("college_text") or [])
    keys = set(rec.get("home_keys") or [])
    found = False
    for group in ("authors", "investigators"):
        for p in rec[group]:
            hit = bool(p.get("home") or _link_holds(p, confirm))
            for aff in p.get("affiliations") or []:
                for seg in re.split(r";", aff):
                    if pattern.search(seg):
                        hit = True
                        named = find_colleges(seg, ar_map)
                        colleges += named
                        # This affiliation's department text counts when it names no known college:
                        # "Department of Pediatric Dentistry, City University Ajman" (none named) or
                        # "Pharmacy Department, College of Health Sciences" (a college that is gone).
                        known = any(rx.search(n) for n in named for rx in college_res) if college_res \
                            else bool(named)
                        if not known:
                            texts.append(pattern.sub(" ", seg))
            p["home"] = hit
            if hit:
                found = True
                keys.add(name_key(p.get("family", ""), p.get("given", "")))
                if p.get("orcid"):
                    keys.add("orcid:" + p["orcid"])
    rec["home_keys"] = sorted(k for k in keys if k)
    rec["college_hint"] = sorted(set(colleges))
    rec["college_text"] = sorted(set(texts))
    return found


# ----------------------------------------------------------------------------- clustering
class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, i):
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def _keys(rec: dict) -> list[str]:
    ks = []
    if rec.get("doi"):
        ks.append("doi:" + rec["doi"])
    if rec.get("pmid"):
        ks.append("pmid:" + rec["pmid"])
    if rec.get("openalex"):
        ks.append("oa:" + rec["openalex"])
    y = (rec.get("pub_date") or rec.get("epub_date") or {}).get("year")
    tk = title_key(rec.get("title", ""), y)
    if tk and len(tk) > 25:
        ks.append("t:" + tk)
        # An ORCID or form entry without DOI/PMID often gives the year one off (online vs print),
        # so let it also join the same title one year either side.
        if not (rec.get("doi") or rec.get("pmid")) and str(y).isdigit():
            ks += ["t:" + title_key(rec["title"], int(y) + d) for d in (-1, 1)]
    # A title completed with its Crossref subtitle still matches copies that only have the main title.
    sk = title_key(rec.get("title_short", ""), y)
    if sk and len(sk) > 25:
        ks.append("t:" + sk)
    return ks


def cluster(records: list[dict]) -> list[list[dict]]:
    uf = _UF(len(records))
    first: dict[str, int] = {}
    for i, r in enumerate(records):
        for k in _keys(r):
            if k in first:
                uf.union(i, first[k])
            else:
                first[k] = i
    groups: dict[int, list[dict]] = {}
    for i, r in enumerate(records):
        groups.setdefault(uf.find(i), []).append(r)
    return list(groups.values())


def published_elsewhere(group: list[dict], hint: re.Pattern | None = None) -> bool:
    """True when a work is here only because staff list it on ORCID, yet the article itself gives every
    one of those authors an affiliation that is not the university. An ORCID profile shows where someone
    is employed, not what they signed the paper with. Works whose affiliations are unknown are kept, and
    so are faculty submissions. `hint` recognises loose spellings of the university, trusted only here
    because the author's ORCID profile names the university too."""
    if any(r["source"] == "Faculty submission" for r in group):
        return False
    listed = [r for r in group if r["source"] == "ORCID"]
    others = [a for r in group if r["source"] != "ORCID" for a in r["authors"] + r["investigators"]]
    if not listed or any(a.get("home") for a in others):
        return False
    for me in (r["authors"][0] for r in listed):
        given = re.sub(r"^(?:(?:dr|prof|professor)\b\.?\s*)+", "", me.get("given", ""), flags=re.I)  # "Dr. Sara"
        key = name_key(me.get("family", ""), given)
        affs = [x for a in others for x in a.get("affiliations") or []
                if (me.get("orcid") and a.get("orcid") == me["orcid"])
                or name_key(a.get("family", ""), a.get("given", "")) == key]
        if not affs or (hint and any(hint.search(x) for x in affs)):
            return False
    return True


def drop_published_elsewhere(groups: list[list[dict]], hint: re.Pattern | None = None) -> list[list[dict]]:
    """Leave those works out, with any second copy the same person lists on ORCID (same title, e.g. under
    the journal's older DOI) for which no affiliations are known."""
    def copies(g):
        return {(title_key(r["title"], ""), a.get("orcid")) for r in g if r["source"] == "ORCID"
                for a in r["authors"][:1] if len(title_key(r["title"], "")) > 25}
    out = [g for g in groups if published_elsewhere(g, hint)]
    gone, ids = set().union(*map(copies, out)), {id(g) for g in out}
    return [g for g in groups if id(g) not in ids
            and not (all(r["source"] == "ORCID" for r in g) and copies(g) & gone)]


# ----------------------------------------------------------------------------- merging
SCALARS = ["pmid", "doi", "pmcid", "openalex", "title", "journal", "journal_abbr", "issn", "publisher", "volume",
           "issue", "pages", "pub_date", "epub_date", "entrez_date", "status", "url", "license", "oa_url", "slug_title"]
DATES = ["pub_date", "epub_date", "entrez_date"]


def apply_corrections(rec: dict, corrections: list[dict]) -> bool:
    """Checked details from config.yml ("corrections") replace what a source got wrong. "match" is a
    DOI, a PMID or an ORCID work ("iD:put-code"). The page keeps the address it already had."""
    ids = {rec.get("doi"), rec.get("pmid"), rec.get("orcid_put")} - {"", None}
    fix = next((c for c in corrections or []
                if (norm_doi(str(c["match"])) or str(c["match"])) in ids), None)
    if not fix:
        return False
    if fix.get("title"):
        rec["slug_title"] = rec["title"]
        rec["title"], rec["title_html"] = fix["title"], ""
    if fix.get("date"):
        rec["pub_date"], rec["epub_date"] = iso_to_parts(str(fix["date"])), None
    for k in ("journal", "volume", "issue", "pages", "url"):
        if fix.get(k):
            rec[k] = str(fix[k])
    if fix.get("authors"):  # full list as printed; the university author is recognised by surname
        old = [a for a in rec.get("authors") or [] if a.get("home")]
        new = []
        for full in fix["authors"]:
            given, _, family = full.rpartition(" ")
            a = person(given, family)
            was = next((o for o in old if o["family"].split()[-1:] == [family]), None)
            if was:
                a.update(home=True, orcid=was["orcid"], affiliations=was["affiliations"])
            new.append(a)
        if not old or any(a["home"] for a in new):
            rec["authors"] = new
    return True


def merge_group(group: list[dict]) -> dict:
    group = sorted(group, key=_rank)
    m = {k: v for k, v in group[0].items()}
    for k in SCALARS:
        if not m.get(k):
            m[k] = next((r[k] for r in group if r.get(k)), m.get(k))
    for k in DATES:  # a date that has not arrived yet gives way to another source's real one
        m[k] = known_date(*(r.get(k) for r in group)) or m.get(k)
    # a PubMed or Crossref title keeps its italics/sub/superscripts
    m["title_html"] = next((r["title_html"] for r in group if r.get("title_html")), "") or html.escape(m["title"])
    # structured abstract (several labelled parts) first, otherwise the longest
    abstracts = [r["abstract"] for r in group if r.get("abstract")]
    m["abstract"] = max(abstracts, key=lambda a: (len(a) > 1, sum(len(s["text"]) for s in a))) if abstracts else []
    # authors: the fullest list from the most reliable source
    lists = [r["authors"] for r in group if r.get("authors")]
    best = max(lists, key=len) if lists else []
    pm = next((r["authors"] for r in group if r["source"] == "PubMed" and r.get("authors")), None)
    m["authors"] = [dict(a) for a in (pm if pm and len(pm) >= 0.8 * len(best) else best)]
    m["investigators"] = next((r["investigators"] for r in group if r.get("investigators")), [])
    # one type, with PubMed's review/erratum detection trusted first
    types = [r["type"] for r in group if r.get("type")]
    m["type"] = "skip" if "skip" in types[:1] else next((t for t in types if t not in ("article", "other")),
                                                        types[0] if types else "article")
    m["keywords"] = next((r["keywords"] for r in group if r.get("keywords")), [])
    m["mesh"] = next((r["mesh"] for r in group if r.get("mesh")), [])
    m["pub_types"] = next((r["pub_types"] for r in group if r.get("pub_types")), [])
    m["topic"] = next((r["topic"] for r in group if r.get("topic")), {})
    cites = [r["cited_by"] for r in group if isinstance(r.get("cited_by"), int)]
    m["cited_by"] = max(cites) if cites else None
    m["top10"] = any(r.get("top10") for r in group)
    m["retracted"] = any(r.get("retracted") for r in group)
    declared = next((r["language"] for r in group if r.get("language")), "")
    m["language"] = detect_lang(m["title"], declared)
    m["sources"] = sorted({r["source"] for r in group}, key=lambda s: PRIORITY.index(s) if s in PRIORITY else 9)
    keys = set().union(*[set(r.get("home_keys") or []) for r in group])
    m["college_hint"] = sorted(set().union(*[set(r.get("college_hint") or []) for r in group]))
    m["college_text"] = sorted(set().union(*[set(r.get("college_text") or []) for r in group]))
    # carry university flags and affiliations onto the chosen author list
    by_key = {}
    for r in group:
        for a in r["authors"]:
            k = name_key(a.get("family", ""), a.get("given", ""))
            if a.get("home"):
                by_key.setdefault(k, a)
    for a in m["authors"] + m["investigators"]:
        k = name_key(a.get("family", ""), a.get("given", ""))
        if a.get("home") or k in keys or (a.get("orcid") and "orcid:" + a["orcid"] in keys):
            a["home"] = True
            src = by_key.get(k)
            if src:
                if not a.get("affiliations"):
                    a["affiliations"] = src.get("affiliations") or []
                if not a.get("orcid"):
                    a["orcid"] = src.get("orcid") or ""
    if not any(a.get("home") for a in m["authors"] + m["investigators"]):
        # names could not be matched (e.g. transliteration): add the university authors from other sources
        extra = [dict(a) for a in by_key.values()]
        m["authors"] = m["authors"] + extra if m["authors"] else extra
    return m

#!/usr/bin/env python3
"""
Nightly research feed builder for the university.

Sources (each optional, each cached so one failing source never empties the page):
  PubMed     - biomedical papers, structured abstracts, PubMed links
  OpenAlex   - every discipline and language; the backbone (needs free OPENALEX_API_KEY)
  Crossref   - newly registered DOIs with the university in an author affiliation
  ORCID      - works listed by staff who name the university as employer (Arabic, books, local journals)
  Faculty submissions - a Google Form/Sheet or data/submissions.csv for anything still missing

Usage:
  python scripts/build.py                 nightly run (all enabled sources)
  python scripts/build.py --offline       rebuild the site from cached data, no internet
  python scripts/build.py --fixtures      build from the sample files in tests/fixtures (no internet)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import io
import json
import math
import os
import random
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge as M  # noqa: E402
import src_crossref  # noqa: E402
import src_openalex  # noqa: E402
import src_orcid  # noqa: E402
import src_pubmed  # noqa: E402
import covers  # noqa: E402
import people as people_mod  # noqa: E402
import rankings  # noqa: E402
import src_sheet  # noqa: E402
from common import (ARABIC_RE, LANG_NAMES, TYPE_LABELS, Http, date_key, date_label, known_date,  # noqa: E402
                    log, name_key, norm_doi, short_hash, smart_title, warn)
from src_pubmed import parse_article  # noqa: E402,F401  (re-exported for tests)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
IMG_DIR = DATA / "images"
STATE_FILE = DATA / "state.json"
SITE = ROOT / "_site"
FONTS = ROOT / "assets" / "fonts"
TODAY = dt.date.today()
UAE = dt.timezone(dt.timedelta(hours=4))
DATE_UNKNOWN = "Date to be confirmed"


# ============================================================================ caches
def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


class SourceCache:
    """{key: {"rec": record, "seen": "YYYY-MM-DD"}} per source. Entries not seen for N days are dropped."""

    def __init__(self, name: str, keep_days: int):
        self.path = CACHE / f"{name}.json"
        self.items = load_json(self.path, {})
        self.keep_days = keep_days

    def put(self, key: str, rec: dict) -> None:
        self.items[key] = {"rec": rec, "seen": TODAY.isoformat()}

    def touch(self, key: str) -> None:
        if key in self.items:
            self.items[key]["seen"] = TODAY.isoformat()

    def expire(self) -> int:
        old = [k for k, v in self.items.items()
               if (TODAY - dt.date.fromisoformat(v["seen"])).days > self.keep_days]
        for k in old:
            del self.items[k]
        return len(old)

    def records(self) -> list[dict]:
        return [v["rec"] for v in self.items.values()]

    def save(self) -> None:
        save_json(self.path, self.items)


# ============================================================================ harvesting
def harvest(cfg: dict, http: Http | None, fixtures: Path | None) -> tuple[list[dict], dict]:
    uni, src = cfg["university"], cfg["sources"]
    pattern = re.compile(uni["affiliation_pattern"], re.I)
    keep = int(cfg["fetch"].get("keep_missing_days", 30))
    caches = {n: SourceCache(n, keep) for n in ("pubmed", "openalex", "crossref", "orcid", "sheet")}
    doi_cache = load_json(CACHE / "doi_lookup.json", {})
    subtitles = load_json(CACHE / "subtitles.json", {})
    report = {}

    def run(name, fn):
        try:
            fn()
            report[name] = "ok"
        except Exception as e:  # one source failing must not stop the others
            report[name] = f"failed: {e.__class__.__name__}: {str(e)[:160]}"
            warn(f"{name} could not be reached tonight; keeping its previous results. ({report[name]})")

    if fixtures:
        for r in src_pubmed_fixture(fixtures / "pubmed.xml"):
            caches["pubmed"].put(r["pmid"], r)
        for w in load_json(fixtures / "openalex.json", {"results": []})["results"]:
            r = src_openalex.to_record(w, uni["openalex_id"])
            caches["openalex"].put(r["openalex"], r)
        for it in load_json(fixtures / "crossref.json", {"items": []})["items"]:
            r = src_crossref.to_record(it)
            caches["crossref"].put(r["doi"], r)
        sheet = fixtures / "submissions.csv"
        if sheet.exists():
            for r in src_sheet.parse(sheet.read_text(encoding="utf-8"), require_approval=True):
                caches["sheet"].put(r["sheet_id"], r)
        report = {k: "fixtures" for k in caches}
    elif http:
        if src.get("pubmed", {}).get("enabled", True):
            def pubmed():
                key = os.getenv("NCBI_API_KEY")
                http.gaps["eutils.ncbi.nlm.nih.gov"] = 0.12 if key else 0.4
                ids = src_pubmed.search(http, " ".join(uni["pubmed_query"].split()), key)
                c = caches["pubmed"]
                days = int(cfg["fetch"].get("refresh_recent_days", 120))
                todo = []
                for p in ids:
                    c.touch(p)
                    old = c.items.get(p)
                    if not old:
                        todo.append(p)
                        continue
                    when = old["rec"].get("epub_date") or old["rec"].get("pub_date") or {}
                    try:
                        age = (TODAY - dt.date.fromisoformat(date_key(when))).days
                    except ValueError:
                        age = 0
                    if age <= days or not old["rec"].get("volume"):
                        todo.append(p)
                for r in src_pubmed.fetch(http, todo, key):
                    c.put(r["pmid"], r)
                log(f"PubMed: {len(todo)} records downloaded or refreshed")
            run("PubMed", pubmed)

        oa_key = os.getenv("OPENALEX_API_KEY", "")
        if src.get("openalex", {}).get("enabled", True):
            if not oa_key:
                report["OpenAlex"] = "skipped: no OPENALEX_API_KEY secret"
                warn("OpenAlex skipped: add the free OPENALEX_API_KEY secret to include all disciplines.")
            else:
                def openalex():
                    for r in src_openalex.harvest(http, uni["openalex_id"], uni["search_names"], oa_key):
                        caches["openalex"].put(r["openalex"], r)
                run("OpenAlex", openalex)

        if src.get("crossref", {}).get("enabled", True):
            def crossref():
                days = int(src["crossref"].get("days", 60))
                for r in src_crossref.harvest(http, uni["search_names"], pattern, days):
                    caches["crossref"].put(r["doi"], r)
                # Crossref only looks back N days, so keep earlier finds as long as their DOI resolves elsewhere
                for v in caches["crossref"].items.values():
                    if v["rec"]["doi"] in {r["doi"] for r in caches["openalex"].records()}:
                        v["seen"] = TODAY.isoformat()
            run("Crossref", crossref)

        if src.get("orcid", {}).get("enabled", True):
            def orcid():
                people_path = CACHE / "orcid_people.json"
                people = load_json(people_path, {})
                http.gaps["pub.orcid.org"] = 0.08
                recs = src_orcid.harvest(http, uni["ror"], uni["search_names"], pattern, people, src["orcid"])
                for r in recs:
                    caches["orcid"].put(r["orcid_put"], r)
                save_json(people_path, people)
            run("ORCID", orcid)

        sub = src.get("submissions", {})
        if sub.get("enabled", True):
            def sheet():
                recs = src_sheet.harvest(http, sub.get("csv_url", ""), DATA / "submissions.csv",
                                         sub.get("require_approval", True))
                caches["sheet"].items = {}
                for r in recs:
                    caches["sheet"].put(r["sheet_id"], r)
            run("Faculty submissions", sheet)

        # Complete ORCID and sheet entries that only have a DOI, from OpenAlex (then Crossref).
        known = {r["doi"] for n in ("pubmed", "openalex", "crossref") for r in caches[n].records() if r["doi"]}
        wanted = sorted({r["doi"] for n in ("orcid", "sheet") for r in caches[n].records()
                         if r["doi"] and r["doi"] not in known and r["doi"] not in doi_cache})
        if wanted:
            def lookup():
                found = src_openalex.by_dois(http, wanted, uni["openalex_id"], oa_key) if oa_key else {}
                for d in wanted[:200]:
                    rec = found.get(d) or src_crossref.by_doi(http, d)
                    doi_cache[d] = {"rec": rec, "checked": TODAY.isoformat()}
                log(f"DOI look-ups: {len(wanted)} works from ORCID/submissions completed")
            run("DOI look-ups", lookup)
        # Citations keep growing, so works known only through a look-up are read again every week.
        days = int(cfg["fetch"].get("doi_refresh_days", 7))
        old = sorted(d for d, v in doi_cache.items() if (v.get("rec") or {}).get("source") != "Crossref" and (
            "top10" not in (v.get("rec") or {}) or (TODAY - dt.date.fromisoformat(v["checked"])).days >= days))
        if oa_key and old:
            def refresh():
                for d, rec in src_openalex.by_dois(http, old, uni["openalex_id"], oa_key).items():
                    doi_cache[d] = {"rec": rec, "checked": TODAY.isoformat()}
                log(f"DOI look-ups: {len(old)} earlier works read again for new citations")
            run("DOI refresh", refresh)

        # OpenAlex drops subtitles, so short titles such as "Navigating the Future" are checked once
        # against Crossref, which keeps "The Impact and Advancements of ..." as a separate subtitle.
        from_crossref = {r["doi"] for r in caches["crossref"].records()}
        pool = [r for n in ("openalex", "orcid", "sheet") for r in caches[n].records()]
        pool += [v["rec"] for v in doi_cache.values() if v.get("rec")]
        short = sorted({r["doi"] for r in pool if r.get("doi") and r["doi"] not in from_crossref
                        and r["doi"] not in subtitles and len((r.get("title") or "").split()) <= 6})
        if short:
            def subtitle_lookup():
                cap = int(cfg["fetch"].get("subtitle_lookups_per_night", 150))
                added = 0
                for d in short[:cap]:
                    sub = src_crossref.subtitle_by_doi(http, d)
                    if sub is not None:
                        subtitles[d] = {"sub": sub, "checked": TODAY.isoformat()}
                        added += bool(sub)
                log(f"Subtitles: {min(len(short), cap)} short titles checked, {added} completed")
            run("Subtitles", subtitle_lookup)
    for c in caches.values():
        dropped = c.expire()
        if dropped:
            log(f"{c.path.stem}: {dropped} entries removed (not seen for {keep} days)")
        c.save()
    save_json(CACHE / "doi_lookup.json", doi_cache)
    save_json(CACHE / "subtitles.json", subtitles)

    # Assemble: university authors are recognised per record, then records of the same work are merged.
    ar_map = cfg["university"].get("arabic_colleges") or {}
    confirm = re.compile(uni["link_confirm_pattern"], re.I) if uni.get("link_confirm_pattern") else None
    college_res = [re.compile(c["match"], re.I) for c in cfg.get("colleges") or []]

    def add_subtitle(r):
        sub = (subtitles.get(r.get("doi") or "") or {}).get("sub")
        if sub and sub.lower() not in r["title"].lower():
            r["title_short"] = r["title"]
            r["title"] = src_crossref.with_subtitle(r["title"], sub)
            if r.get("title_html"):
                r["title_html"] = src_crossref.with_subtitle(r["title_html"], html.escape(sub, quote=False))
        return r

    records = []
    for name, c in caches.items():
        for r in c.records():
            r = add_subtitle(json.loads(json.dumps(r)))
            M.apply_corrections(r, cfg.get("corrections"))
            if M.mark_university(r, pattern, ar_map, confirm, college_res) or name in ("orcid", "sheet"):
                records.append(r)
    wanted_dois = {r["doi"] for r in records if r["source"] in ("ORCID", "Faculty submission") and r["doi"]}
    for d in wanted_dois:
        hit = (doi_cache.get(d) or {}).get("rec")
        if hit:
            r = add_subtitle(json.loads(json.dumps(hit)))
            r["source"] = r.get("source") or "OpenAlex"
            M.apply_corrections(r, cfg.get("corrections"))
            M.mark_university(r, pattern, ar_map, confirm, college_res)
            records.append(r)
    groups = M.cluster(records)
    loose = re.compile(uni["orcid_affiliation_hint"], re.I) if uni.get("orcid_affiliation_hint") else None
    kept = M.drop_published_elsewhere(groups, loose)
    if len(kept) < len(groups):
        log(f"ORCID: {len(groups) - len(kept)} works left out, the article gives the author another affiliation")
    merged = [M.merge_group(g) for g in kept]
    merged = [m for m in merged if m.get("type") != "skip" and m.get("title")]
    excluded = set(cfg.get("exclude_types") or [])
    merged = [m for m in merged if m.get("type") not in excluded]
    front = re.compile(cfg["exclude_titles"], re.I) if cfg.get("exclude_titles") else None
    if front:
        merged = [m for m in merged if not front.fullmatch(re.sub(r"[\W_]+", " ", m["title"]).strip())]
    filled = person_colleges(merged, load_json(CACHE / "orcid_people.json", {}), cfg)
    if filled:
        log(f"Colleges: {filled} publications placed from their authors' ORCID departments")
    log(f"Merged: {len(records)} source records -> {len(merged)} unique publications")
    return merged, report


def src_pubmed_fixture(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [parse_article(e) for e in ET.parse(path).getroot().findall("PubmedArticle")]


# ============================================================================ enrichment
def slug_for(rec: dict) -> str:
    if rec.get("doi"):
        s = re.sub(r"[^a-z0-9]+", "-", rec["doi"].lower()).strip("-")
        return s[:70] + ("-" + short_hash(rec["doi"], 6) if len(s) > 70 else "")
    if rec.get("pmid"):
        return f"pmid-{rec['pmid']}"
    return "w-" + short_hash((rec.get("slug_title") or rec["title"]).lower())


def unique_slug(rec: dict, seen: set) -> None:
    """Two different works can share a slug (e.g. same title, no DOI or PMID). Give the later one a
    suffix built from its own details, so its page address stays the same from night to night."""
    base = rec["slug"]
    if base in seen:
        first = (rec.get("authors") or [{}])[0].get("short", "")
        detail = "|".join(str(x) for x in (rec["title"].lower(), rec.get("year", ""), rec.get("journal_display", ""),
                                           first, rec.get("type", ""), rec.get("url", "")))
        rec["slug"] = f"{base}-{short_hash(detail, 6)}"
        n = 2
        while rec["slug"] in seen:
            rec["slug"] = f"{base}-{short_hash(detail, 6)}-{n}"
            n += 1
    seen.add(rec["slug"])


def enrich(rec: dict) -> dict:
    # A date still to come is never shown as the publication date: the online date stands in, and with
    # no other date the paper says so until its date arrives or is corrected in config.yml.
    best = known_date(rec.get("epub_date"), rec.get("pub_date"), rec.get("entrez_date"))
    issue_date = known_date(rec.get("pub_date"), best)
    rec["date_known"] = bool(best)
    rec["sort_key"] = date_key(best)
    rec["year"] = (issue_date or {}).get("year", "")
    rec["date_label"] = date_label(best) or DATE_UNKNOWN
    rec["journal_display"] = smart_title(rec.get("journal") or "") or rec.get("journal_abbr") or rec.get("publisher", "")
    venue = rec.get("journal_abbr") or rec["journal_display"]
    cite = f"{venue}. {date_label(issue_date) or rec['date_label']}" if venue else rec["date_label"]
    if rec["volume"]:
        cite += f";{rec['volume']}"
        if rec["issue"]:
            cite += f"({rec['issue']})"
        if rec["pages"]:
            cite += f":{rec['pages']}"
    elif rec["pages"]:
        cite += f":{rec['pages']}"
    cite += "."
    if rec.get("status") == "aheadofprint" or (rec["type"] in ("article", "review") and not rec["volume"]
                                                and rec.get("pmid")):
        cite += " Online ahead of print."
    rec["citation"] = cite
    names = [a["short"] for a in rec["authors"]]
    author_str = (", ".join(names[:6]) + (", et al." if len(names) > 6 else ".")) if names else ""
    rec["full_citation"] = " ".join(x for x in [
        author_str, rec["title"].rstrip(".") + ".", cite, f"doi:{rec['doi']}." if rec["doi"] else "",
        f"PMID: {rec['pmid']}." if rec.get("pmid") else ""] if x)
    rec["pubmed_url"] = f"https://pubmed.ncbi.nlm.nih.gov/{rec['pmid']}/" if rec.get("pmid") else ""
    rec["doi_url"] = f"https://doi.org/{rec['doi']}" if rec["doi"] else ""
    rec["pmc_url"] = f"https://pmc.ncbi.nlm.nih.gov/articles/{rec['pmcid']}/" if rec.get("pmcid") else ""
    rec["read_url"] = rec["doi_url"] or rec.get("url") or rec["pubmed_url"]
    rec["abstract_text"] = " ".join((f"{s['label']}: " if s["label"] else "") + s["text"] for s in rec["abstract"])
    rec["is_review"] = rec["type"] == "review"
    rec["open_access"] = bool(rec.get("pmcid") or rec.get("oa_url"))
    rec["free_url"] = rec["pmc_url"] or rec.get("oa_url") or ""
    rec["type_label"] = TYPE_LABELS.get(rec["type"], "Other")
    rec["lang_label"] = LANG_NAMES.get(rec["language"], rec["language"].upper())
    rec["is_rtl"] = rec["language"] == "ar" or bool(ARABIC_RE.search(rec["title"][:40]))
    rec["slug"] = slug_for(rec)
    return rec


def match_colleges(hints, cfg: dict) -> set:
    """Free-text college/department names -> the official college names in config.yml."""
    official = cfg.get("colleges") or []
    aliases = {re.sub(r"\s+", " ", k).strip().lower(): v for k, v in (cfg.get("college_aliases") or {}).items()}
    cols = set()
    for hint in hints or []:
        h = aliases.get(re.sub(r"\s+", " ", hint).strip().lower(), hint)
        hit = next((c["name"] for c in official if re.search(c["match"], h, re.I)), None)
        if hit:
            cols.add(hit)
    return cols


def own_colleges(rec: dict, cfg: dict) -> set:
    """Colleges from the paper's own affiliations: named colleges, plus the department text of any
    affiliation whose named college (if any) is not a known one."""
    return match_colleges(rec.get("college_hint"), cfg) | match_colleges(rec.get("college_text"), cfg)


def person_colleges(records: list[dict], people: dict, cfg: dict) -> int:
    """Many sources name only the university. Where a paper's own text gives no college, use the
    department its CUA authors list on their ORCID profiles. Matched by ORCID iD, otherwise by
    surname + first initial when that is unique among staff. Returns how many papers gained one."""
    by_orcid, by_name = {}, {}
    for oid, p in people.items():
        cols = match_colleges([p.get("college") or ""], cfg) if p.get("windows") else set()
        if cols:
            by_orcid[oid] = cols
            by_name.setdefault(name_key(p.get("family", ""), p.get("given", "")), []).append(cols)
    by_name = {k: v[0] for k, v in by_name.items() if k and len(v) == 1}
    filled = 0
    for r in records:
        found = set()
        for a in r.get("authors") or []:
            if a.get("home"):
                found |= by_orcid.get(a.get("orcid") or "") or by_name.get(
                    name_key(a.get("family", ""), a.get("given", "")), set())
        r["person_colleges"] = sorted(found)
        filled += bool(found) and not own_colleges(r, cfg)
    return filled


def derive(rec: dict, cfg: dict, state: dict) -> None:
    """Fields that depend on config, recomputed on every build."""
    official = cfg.get("colleges") or []
    cols = own_colleges(rec, cfg) or set(rec.get("person_colleges") or [])
    rec["college_list"] = sorted(cols) or ["College not stated"]

    score: dict[str, int] = {}
    college_disc = {c["name"]: c.get("discipline") for c in official}
    for c in sorted(cols):  # fixed order, so ties give the same disciplines every night
        if college_disc.get(c):
            score[college_disc[c]] = score.get(college_disc[c], 0) + 2
    terms = " ; ".join(rec["keywords"] + rec["mesh"])
    topic = " ; ".join((rec.get("topic") or {}).get(k, "") for k in ("field", "subfield", "name"))
    for d in cfg.get("disciplines") or []:
        pat = re.compile(d["match"], re.I)
        s = (4 * bool(pat.search(rec["journal"] or "")) + 4 * bool(pat.search(topic))
             + 2 * min(len(pat.findall(terms)), 2) + min(len(pat.findall(rec["title"])), 2))
        if s:
            score[d["name"]] = score.get(d["name"], 0) + s
    ranked = sorted((kv for kv in score.items() if kv[1] >= 2), key=lambda kv: -kv[1])
    rec["discipline_list"] = [k for k, _ in ranked[:3]] or ["Other"]

    st = state.setdefault(rec["slug"], {"first_seen": TODAY.isoformat()})
    rec["first_seen"] = st["first_seen"]
    rec["is_new"] = (TODAY - dt.date.fromisoformat(st["first_seen"])).days <= 14

    people = rec["authors"] + [p for p in rec["investigators"] if p.get("home")]
    rec["home_authors"] = list(dict.fromkeys(p["name"] for p in people if p.get("home")))
    shown = [i for i, p in enumerate(people) if i < 4 or p.get("home")][:14]
    disp, last = [], -1
    for i in shown:
        if i != last + 1:
            disp.append({"gap": True})
        disp.append({"name": people[i]["short"], "home": people[i].get("home", False)})
        last = i
    rec["author_display"] = disp
    rec["authors_hidden"] = len(people) - len(shown)
    rec["slug_colleges"] = "|".join(rec["college_list"])
    rec["slug_disciplines"] = "|".join(rec["discipline_list"])


def rank(recs: list[dict], cfg: dict) -> dict:
    """Who is who, then the numbers for the Rankings page. Also sets each card's author ids."""
    uni = cfg["university"]
    profiles = load_json(CACHE / "orcid_people.json", {})
    people = people_mod.identify(recs, profiles, cfg.get("people"))
    pattern, ar_map = re.compile(uni["affiliation_pattern"], re.I), uni.get("arabic_colleges") or {}

    def own(a):
        segs = [s for aff in a.get("affiliations") or [] for s in aff.split(";") if pattern.search(s)]
        return match_colleges([c for s in segs for c in M.find_colleges(s, ar_map)], cfg) or \
            match_colleges([pattern.sub(" ", s) for s in segs], cfg)
    listed = {pid: match_colleges([(profiles.get(o) or {}).get("college") or "" for o in p["orcids"]], cfg)
              for pid, p in people.items()}
    data = rankings.compute(recs, people, rankings.colleges_of_people(recs, own, listed),
                            [c["name"] for c in cfg.get("colleges") or []], dt.datetime.now(UAE).year)
    former = {c["name"] for c in cfg.get("colleges") or [] if c.get("former")}
    for c in data["colleges"]:
        c["former"] = c["name"] in former
    for r in recs:
        ids = dict.fromkeys(a["pid"] for a in r["authors"] + r["investigators"] if a.get("home"))
        r["people_attr"] = "|".join(f"{i}:{people[i]['name']}" for i in ids)
    return data


# ============================================================================ images
W, H = 1200, 630
COVER_VERSION = "2"  # raise to redraw every generated cover after a design change
_cmaps: dict[str, set] = {}


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size, layout_engine=ImageFont.Layout.BASIC)


def _cmap(name: str) -> set:
    if name not in _cmaps:
        from fontTools.ttLib import TTFont
        _cmaps[name] = set(TTFont(str(FONTS / name)).getBestCmap().keys())
    return _cmaps[name]


class Text:
    """Draws text with per-character font fallback (Montserrat -> Noto Naskh Arabic -> DejaVu)."""

    def __init__(self, names: list[str], size: int):
        self.names = names
        self.fonts = [_font(n, size) for n in names]
        self.size = size

    def runs(self, s: str):
        out = []
        for ch in s:
            idx = next((i for i, n in enumerate(self.names) if ord(ch) in _cmap(n) or ch == " "), len(self.names) - 1)
            if out and out[-1][0] == idx:
                out[-1][1] += ch
            else:
                out.append([idx, ch])
        return out

    def width(self, d, s: str) -> float:
        return sum(d.textlength(t, font=self.fonts[i]) for i, t in self.runs(s))

    def draw(self, d, xy, s: str, fill, align="left"):
        x, y = xy
        if align == "right":
            x -= self.width(d, s)
        for i, t in self.runs(s):
            d.text((x, y), t, font=self.fonts[i], fill=fill)
            x += d.textlength(t, font=self.fonts[i])


def _visual(s: str) -> str:
    """Arabic: join letters and order right-to-left for drawing."""
    if not ARABIC_RE.search(s):
        return s
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(s))


def _wrap(d, text: str, tx: Text, width: float, max_lines: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if tx.width(d, _visual(trial)) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while tx.width(d, _visual(last + " …")) > width and " " in last:
            last = last.rsplit(" ", 1)[0]
        lines[-1] = last.rstrip(",;:") + " …"
    return lines


def _hex(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


_COVER_CHARS = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u00ad": "", "\u200b": ""})


def cover_text(s: str) -> str:
    """Characters the cover fonts lack (Unicode hyphens, soft hyphens) drawn as plain ones."""
    return (s or "").translate(_COVER_CHARS)


def cover_theme(rec: dict, cfg: dict) -> tuple[str, str]:
    """(theme, label) for a work: its first college's theme, else its first discipline's, else none."""
    col = next((c for c in rec.get("college_list") or [] if c != "College not stated"), "")
    if col:
        theme = next((c.get("cover") for c in cfg.get("colleges") or [] if c["name"] == col), None)
        if theme:
            return theme, col
    for dname in rec.get("discipline_list") or []:
        theme = next((x.get("cover") for x in cfg.get("disciplines") or [] if x["name"] == dname), None)
        if theme:
            return theme, dname
    return "network", ""


def make_cover(rec: dict, cfg: dict, path: Path) -> None:
    """1200x630 cover in the university's colours, with an illustration and accent colour chosen by the
    work's college (or discipline), large enough to read on a phone and in a LinkedIn preview."""
    S = 2
    b = cfg["site"]["brand"]
    ink, ink2, orange = _hex(b["ink"]), _hex(b["ink_2"]), _hex(b["primary"])
    theme, label_txt = cover_theme(rec, cfg)
    accent = _hex((cfg["site"].get("cover_themes") or {}).get(theme, b["primary"]))
    rtl = rec.get("is_rtl", False)
    img = Image.new("RGB", (W * S, H * S), ink)
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(0, H * S, 4):
        d.rectangle([0, y, W * S, y + 4], fill=_mix(ink, ink2, y / (H * S)))
    # a soft glow of the accent colour behind the illustration
    gx = int(W * S * (0.22 if rtl else 0.78))
    for k in range(14, 0, -1):
        r = int(H * S * 0.06 * k)
        d.ellipse([gx - r, H * S // 2 - r, gx + r, H * S // 2 + r], fill=accent + (4,))

    rnd = random.Random(short_hash(rec["slug"]))
    box = (60 * S, 96 * S, 480 * S, 560 * S) if rtl else (720 * S, 96 * S, 1140 * S, 560 * S)
    motif = covers.MOTIFS.get(theme, covers.network)
    if theme == "humanities":
        glyph = Text(["Montserrat-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "DejaVuSans-Bold.ttf"], 58 * S)
        motif(d, box, accent, rnd, S, glyph_font=lambda dd, xy, g, fill: glyph.draw(dd, xy, _visual(g), fill))
    else:
        motif(d, box, accent, rnd, S)
    # keep the text side calm
    span = int(W * S * 0.60)
    for x in range(0, span, 6):
        t = 1 - x / span
        xx = W * S - x - 6 if rtl else x
        d.rectangle([xx, 0, xx + 6, H * S], fill=_mix(ink, ink2, 0.4) + (int(235 * t ** 0.6),))

    pad = 60 * S
    edge = W * S - pad if rtl else pad
    al = "right" if rtl else "left"
    uni = cfg["university"]["name_ar"] if rtl else cfg["university"]["name"].upper()
    Text(["Montserrat-SemiBold.ttf", "NotoNaskhArabic-Bold.ttf", "DejaVuSans-Bold.ttf"], 25 * S).draw(
        d, (edge, pad - 6 * S), _visual(uni), (255, 255, 255, 235), al)
    bar_x = edge - 72 * S if rtl else edge
    d.rectangle([bar_x, pad + 34 * S, bar_x + 72 * S, pad + 39 * S], fill=orange)
    y = pad + 58 * S
    if label_txt:  # college (or discipline) chip in the theme colour
        chip = Text(["Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"], 22 * S)
        txt = label_txt.upper()
        cw = chip.width(d, txt) + 30 * S
        cx0 = edge - cw if rtl else edge
        d.rounded_rectangle([cx0, y, cx0 + cw, y + 42 * S], radius=int(21 * S), fill=accent + (255,))
        chip.draw(d, (cx0 + 15 * S, y + 8 * S), txt, ink)
        y += 66 * S
    else:
        y += 14 * S

    text_w = int(W * S * 0.585) - pad
    title_fonts = (["NotoNaskhArabic-Bold.ttf", "Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"] if rtl else
                   ["Montserrat-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "DejaVuSans-Bold.ttf"])
    bottom = H * S - pad - 98 * S          # leave room for venue and year
    factor = 1.42 if rtl else 1.16
    sizes = (64, 58, 52, 48, 44)
    for size in sizes:
        tx = Text(title_fonts, size * S)
        lh = int(size * factor * S)
        max_lines = max(1, (bottom - y) // lh)
        lines = _wrap(d, cover_text(rec["title"]), tx, text_w, max_lines)
        if not lines[-1].endswith("…") or size == sizes[-1]:
            break
    for ln in lines:
        tx.draw(d, (edge, y - (6 * S if rtl else 0)), _visual(ln), (255, 255, 255), al)
        y += lh

    jt = Text(["Montserrat-Medium.ttf", "NotoNaskhArabic-Regular.ttf", "DejaVuSans.ttf"], 28 * S)
    venue = _wrap(d, cover_text(rec["journal_display"] or rec["type_label"]), jt, text_w, 1)[0]
    jt.draw(d, (edge, H * S - pad - 72 * S), _visual(venue), (255, 255, 255, 225), al)
    meta = " · ".join(x for x in [str(rec.get("year") or ""), rec["type_label"]] if x)
    Text(["Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"], 25 * S).draw(d, (edge, H * S - pad - 28 * S), meta,
                                                                       orange, al)
    img.resize((W, H), Image.LANCZOS).save(path, "JPEG", quality=88)


def compose_figure(raw: bytes, path: Path) -> bool:
    try:
        fig = Image.open(io.BytesIO(raw))
        fig.load()
    except Exception:
        return False
    if fig.width < 300 or fig.height < 200:
        return False
    if fig.mode in ("RGBA", "LA", "P"):
        fig = fig.convert("RGBA")
        bg = Image.new("RGB", fig.size, (255, 255, 255))
        bg.paste(fig, mask=fig.split()[-1])
        fig = bg
    fig = fig.convert("RGB")
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    m = 24
    scale = min((W - 2 * m) / fig.width, (H - 2 * m) / fig.height)
    fig = fig.resize((max(1, int(fig.width * scale)), max(1, int(fig.height * scale))), Image.LANCZOS)
    canvas.paste(fig, ((W - fig.width) // 2, (H - fig.height) // 2))
    canvas.save(path, "JPEG", quality=88)
    return True


XLINK = "{http://www.w3.org/1999/xlink}href"


def figure_from_europepmc(http, pmcid: str) -> tuple[list[str], str]:
    r = http.get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML")
    root = ET.fromstring(r.content)
    lic = ""
    for el in root.iter():
        if el.tag.endswith("license") and el.get(XLINK):
            lic = el.get(XLINK)
        elif el.tag.endswith("license_ref") and (el.text or "").strip():
            lic = lic or el.text.strip()
    hrefs = []
    front = root.find("front")
    if front is not None:
        hrefs += [g.get(XLINK) for g in front.iter("graphic") if g.get(XLINK)]
    body = root.find("body")
    if body is not None:
        for fig in body.iter("fig"):
            g = fig.find(".//graphic")
            if g is not None and g.get(XLINK):
                hrefs.append(g.get(XLINK))
                break
    urls = []
    for h in hrefs[:2]:
        base = f"https://europepmc.org/articles/{pmcid}/bin/{h}"
        urls += [base] if re.search(r"\.(jpe?g|png|gif|webp|tiff?)$", h, re.I) else [base + ".jpg", base + ".png"]
    return urls, lic


def figure_from_pmc_html(http, pmcid: str) -> tuple[list[str], str]:
    page = http.get(f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/").text
    m = re.search(r'https?://creativecommons\.org/(licenses|publicdomain)/[^"\'\s<>]+', page)
    urls = re.findall(r'<figure[^>]*>.*?<img[^>]+src="(https://cdn\.ncbi\.nlm\.nih\.gov/pmc/blobs/[^"]+)"', page, re.S)
    return urls[:2], m.group(0) if m else ""


def licence_label(url: str) -> str:
    m = re.search(r"licenses/([a-z\-]+)/(\d\.\d)", url or "")
    if m:
        return f"CC {m.group(1).upper()} {m.group(2)}"
    return "CC0" if "publicdomain" in (url or "") else ""


_figure_budget = {"left": 0}


def ensure_image(rec: dict, cfg: dict, state: dict, http) -> None:
    st = state.setdefault(rec["slug"], {"first_seen": TODAY.isoformat()})
    img = st.get("image") or {}
    out = IMG_DIR / f"{rec['slug']}.jpg"
    if (http and rec.get("pmcid") and img.get("kind") != "figure" and _figure_budget["left"] > 0
            and img.get("figure_attempts", 0) < cfg["fetch"]["figure_retry_nights"]
            and img.get("last_try") != TODAY.isoformat()):
        _figure_budget["left"] -= 1
        img["figure_attempts"] = img.get("figure_attempts", 0) + 1
        img["last_try"] = TODAY.isoformat()
        for finder in (figure_from_europepmc, figure_from_pmc_html):
            try:
                urls, lic = finder(http, rec["pmcid"])
            except Exception:
                continue
            if "creativecommons.org" not in (lic or ""):
                continue
            for u in urls:
                try:
                    if compose_figure(http.get(u).content, out):
                        img.update(kind="figure", source=u, credit=f"Figure from the article ({rec['pmcid']}), "
                                   f"{licence_label(lic) or 'open licence'}")
                        break
                except Exception:
                    continue
            if img.get("kind") == "figure":
                break
    if not (img.get("kind") == "figure" and out.exists()):
        theme, label = cover_theme(rec, cfg)
        h = short_hash(cover_text(rec["title"]) + cover_text(rec["journal_display"]) + str(rec["year"]) + cfg["site"]["brand"]["primary"]
                       + rec["type_label"] + COVER_VERSION + theme + label
                       + str((cfg["site"].get("cover_themes") or {}).get(theme, "")))
        if not out.exists() or img.get("kind") != "generated" or img.get("hash") != h:
            make_cover(rec, cfg, out)
        img.update(kind="generated", credit="Generated cover image", hash=h)
    st["image"] = img
    rec["image"] = {"file": out.name, **img}


# ============================================================================ site
def ris(rec: dict) -> str:
    ty = {"book-chapter": "CHAP", "book": "BOOK", "conference-paper": "CONF", "thesis": "THES",
          "report": "RPRT", "preprint": "UNPB"}.get(rec["type"], "JOUR")
    lines = [f"TY  - {ty}"] + [f"AU  - {a['name']}" for a in rec["authors"]]
    lines += [f"TI  - {rec['title']}", f"T2  - {rec['journal_display']}"]
    lines += [f"PY  - {rec['year']}"] if rec["year"] else []
    for tag, key in (("VL", "volume"), ("IS", "issue"), ("DO", "doi")):
        if rec.get(key):
            lines.append(f"{tag}  - {rec[key]}")
    if rec["pages"]:
        sp, _, ep = rec["pages"].partition("-")
        lines.append(f"SP  - {sp}")
        if ep:
            lines.append(f"EP  - {ep}")
    if rec["abstract_text"]:
        lines.append(f"AB  - {rec['abstract_text']}")
    lines += [f"KW  - {k}" for k in rec["keywords"]]
    lines += [f"UR  - {rec['read_url']}"] + ([f"AN  - PMID:{rec['pmid']}"] if rec.get("pmid") else []) + ["ER  - "]
    return "\r\n".join(lines) + "\r\n"


def bibtex(rec: dict) -> str:
    first = rec["authors"][0]["family"] if rec["authors"] else "anon"
    key = re.sub(r"[^A-Za-z0-9]", "", first) + str(rec["year"]) + short_hash(rec["slug"], 4)
    kind = {"book-chapter": "incollection", "book": "book", "conference-paper": "inproceedings"}.get(rec["type"], "article")
    venue = {"incollection": "booktitle", "inproceedings": "booktitle", "book": "publisher"}.get(kind, "journal")
    fields = {"author": " and ".join(a["name"] for a in rec["authors"]), "title": "{" + rec["title"].rstrip(".") + "}",
              venue: rec["journal_display"], "year": str(rec["year"]), "volume": rec["volume"],
              "number": rec["issue"], "pages": rec["pages"].replace("-", "--"), "doi": rec["doi"],
              "pmid": rec.get("pmid", "")}
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@{kind}{{{key},\n{body}\n}}\n"


def post_text(rec: dict, url: str, cfg: dict) -> str:
    who = rec["home_authors"]
    who_s = (", ".join(who[:3]) + f" and {len(who) - 3} more") if len(who) > 3 else \
        (", ".join(who[:-1]) + (" and " if len(who) > 1 else "") + (who[-1] if who else ""))
    tags = " ".join("#" + t for t in cfg["site"].get("linkedin_hashtags", []))
    lines = [f"New publication from {cfg['university']['name']}:", f"“{rec['title']}”",
             f"Published in {rec['journal_display']}." if rec["journal_display"] else "",
             f"{cfg['university']['short_name']} authors: {who_s}." if who_s else "", url, tags]
    return "\n\n".join(x for x in lines if x)


def ensure_logo(cfg: dict, http) -> str:
    """Official logo, cached in data/brand so the site never depends on the university server."""
    logo = (cfg["site"].get("logo") or "").strip()
    if not logo:
        return ""
    if logo == "PREVIEW":  # local preview only: uses data/brand/logo.png
        (SITE / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(DATA / "brand" / "logo.png", SITE / "assets" / "logo.png")
        return "assets/logo.png"
    if not logo.startswith("http"):
        return logo
    ext = logo.rsplit(".", 1)[-1].lower()[:4]
    local = DATA / "brand" / f"logo.{ext}"
    if not local.exists() and http:
        try:
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(http.get(logo).content)
        except Exception as e:
            warn(f"Could not download the logo ({e.__class__.__name__}); using its web address.")
    if local.exists():
        (SITE / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(local, SITE / "assets" / local.name)
        return f"assets/{local.name}"
    return logo


def render(cfg: dict, recs: list[dict], state: dict, report: dict, http) -> None:
    base = cfg["site"]["base_url"].rstrip("/")
    configured = "YOUR-GITHUB-USERNAME" not in base
    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "images").mkdir(parents=True)
    shutil.copytree(ROOT / "assets", SITE / "assets")
    logo = ensure_logo(cfg, http)
    recs.sort(key=lambda r: (r["sort_key"], r["slug"]), reverse=True)
    for r in recs:
        shutil.copy2(IMG_DIR / r["image"]["file"], SITE / "images" / r["image"]["file"])
        r["page_path"] = f"articles/{r['slug']}/"
        r["page_url"] = f"{base}/articles/{r['slug']}/" if configured else r["page_path"]
        target = r["page_url"] if configured else r["read_url"]
        r["linkedin"] = "https://www.linkedin.com/sharing/share-offsite/?url=" + quote(target, safe="")
        r["post_text"] = post_text(r, target, cfg)
        r["image_url"] = f"{base}/images/{r['image']['file']}" if configured else f"images/{r['image']['file']}"

    def counted(field, other=("Other", "College not stated")):
        counts = {}
        for r in recs:
            for v in (r[field] if isinstance(r[field], list) else [r[field]]):
                counts[v] = counts.get(v, 0) + 1
        return sorted(counts.items(), key=lambda kv: (kv[0] in other, -kv[1], kv[0]))

    now = dt.datetime.now(UAE)
    ranks = rank(recs, cfg)
    per_year = {}
    for r in recs:
        if r["year"]:
            per_year[r["year"]] = per_year.get(r["year"], 0) + 1
    span = sorted(per_year)[-10:]
    peak = max(per_year.values()) if per_year else 1
    stats = {"total": len(recs), "this_year": sum(1 for r in recs if str(r["year"]) == str(now.year)),
             "authors": ranks["totals"]["all"]["authors"],
             "open_access": sum(1 for r in recs if r["open_access"]),
             "languages": len({r["language"] for r in recs})}
    langs = [(LANG_NAMES.get(k, k.upper()), k, n) for k, n in counted("language")]
    types = [(TYPE_LABELS.get(k, k), k, n) for k, n in counted("type")]
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "xml"]))
    env.filters["regex_arabic"] = lambda v: bool(ARABIC_RE.search(v or ""))
    common = dict(cfg=cfg, site=cfg["site"], uni=cfg["university"], brand=cfg["site"]["brand"], logo=logo,
                  updated=now.strftime("%d %b %Y, %H:%M"), base=base, this_year=now.year, report=report)
    page_args = dict(recs=recs, colleges=counted("college_list"), disciplines=counted("discipline_list"),
                     languages=langs, types=types, years=sorted({str(r["year"]) for r in recs if r["year"]},
                                                                reverse=True), stats=stats,
                     year_bars=[{"year": y, "n": per_year[y], "pct": round(100 * per_year[y] / peak)} for y in span])
    (SITE / "index.html").write_text(env.get_template("index.html").render(root="", **page_args, **common),
                                     encoding="utf-8")
    tpl = env.get_template("article.html")
    for r in recs:
        p = SITE / "articles" / r["slug"]
        p.mkdir(parents=True)
        (p / "index.html").write_text(tpl.render(r=r, root="../../", **common), encoding="utf-8")
        (p / "cite.ris").write_text(ris(r), encoding="utf-8")
        (p / "cite.bib").write_text(bibtex(r), encoding="utf-8")
    (SITE / "feed.xml").write_text(env.get_template("feed.xml").render(recs=recs[:50], **common), encoding="utf-8")
    (SITE / "embed.html").write_text(env.get_template("embed.html").render(root="", **common), encoding="utf-8")
    (SITE / "integrate.html").write_text(env.get_template("integrate.html").render(root="", **page_args, **common),
                                         encoding="utf-8")
    (SITE / "rankings.html").write_text(env.get_template("rankings.html").render(root="", ranks=ranks, **common),
                                        encoding="utf-8")
    (SITE / "rankings.json").write_text(json.dumps({"university": cfg["university"]["name"], "updated":
                                                    now.isoformat(timespec="minutes"), **ranks}, ensure_ascii=False),
                                        encoding="utf-8")
    export = {"university": cfg["university"]["name"], "updated": now.isoformat(timespec="minutes"),
              "count": len(recs), "brand": cfg["site"]["brand"], "publications": [{
                  "id": r["slug"], "pmid": r.get("pmid", ""), "doi": r["doi"], "title": r["title"],
                  "title_html": r["title_html"], "authors": [a["short"] for a in r["authors"]][:12],
                  "author_count": len(r["authors"]), "home_authors": r["home_authors"],
                  "journal": r["journal_display"], "citation": r["citation"], "date": r["date_label"],
                  "year": r["year"], "type": r["type"], "type_label": r["type_label"], "language": r["language"],
                  "colleges": r["college_list"], "disciplines": r["discipline_list"],
                  "abstract": r["abstract_text"][:1200], "image": r["image_url"], "image_kind": r["image"]["kind"],
                  "open_access": r["open_access"], "is_new": r["is_new"], "cited_by": r.get("cited_by"),
                  "sources": r["sources"], "page": r["page_url"], "pubmed": r["pubmed_url"],
                  "read": r["read_url"], "linkedin": r["linkedin"]} for r in recs]}
    (SITE / "publications.json").write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    (SITE / ".nojekyll").write_text("")
    log(f"Site written: {len(recs)} publications")


# ============================================================================ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--fixtures", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    http = None
    if not (args.offline or args.fixtures):
        http = Http(cfg["fetch"]["contact_email"], {"api.openalex.org": 0.12, "api.crossref.org": 0.25})
    fixtures = ROOT / "tests" / "fixtures" if args.fixtures else None

    recs, report = harvest(cfg, http, fixtures)
    online = {k: v for k, v in report.items() if k in ("PubMed", "OpenAlex", "Crossref", "ORCID")}
    if http and online and all(not v.startswith(("ok", "skipped")) for v in online.values()):
        warn("Every source failed tonight; the previous site stays online.")
        return 1
    state = load_json(STATE_FILE, {})
    # Figures come from Europe PMC / PMC: few retries and a nightly cap, so a slow server never stalls the run.
    img_http = Http(cfg["fetch"]["contact_email"], {"www.ebi.ac.uk": 0.3, "europepmc.org": 0.3}, retries=1) if http else None
    _figure_budget["left"] = int(cfg["fetch"].get("figure_lookups_per_night", 40))
    recs.sort(key=lambda r: date_key(known_date(r.get("epub_date"), r.get("pub_date"))), reverse=True)  # newest get figures first
    seen_slugs: set[str] = set()
    for r in recs:
        enrich(r)
        unique_slug(r, seen_slugs)
        derive(r, cfg, state)
        ensure_image(r, cfg, state, img_http)
        if not r["date_known"]:
            warn(f"No usable publication date (missing or in the future): \"{r['title'][:90]}\" "
                 f"[{r['doi'] or r.get('orcid_put') or r['slug']}]. Add it under corrections in config.yml.")
    live = {r["slug"] for r in recs}
    for f in IMG_DIR.glob("*.jpg"):
        if f.stem not in live:
            f.unlink()
    save_json(STATE_FILE, {k: v for k, v in state.items() if k in live})
    save_json(DATA / "last_run.json", {"finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                       "publications": len(recs), "sources": report})
    render(cfg, recs, state, report, http)
    return 0


if __name__ == "__main__":
    sys.exit(main())

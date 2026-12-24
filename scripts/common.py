"""Shared helpers: HTTP with polite rate limits, text/date utilities, identifiers."""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import time
import unicodedata
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

INLINE_TAGS = {"i", "b", "sup", "sub", "u", "em", "strong"}
MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
MONTH_NAMES = {v: k for k, v in MONTHS.items()}
ARABIC_RE = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")

LANG3 = {"eng": "en", "ara": "ar", "fre": "fr", "fra": "fr", "spa": "es", "ger": "de", "deu": "de",
         "por": "pt", "ita": "it", "tur": "tr", "per": "fa", "fas": "fa", "urd": "ur", "chi": "zh",
         "zho": "zh", "jpn": "ja", "rus": "ru", "ind": "id", "may": "ms", "msa": "ms"}
LANG_NAMES = {"en": "English", "ar": "Arabic · العربية", "fr": "French", "es": "Spanish", "de": "German",
              "pt": "Portuguese", "it": "Italian", "tr": "Turkish", "fa": "Persian", "ur": "Urdu",
              "zh": "Chinese", "ja": "Japanese", "ru": "Russian", "id": "Indonesian", "ms": "Malay"}

# One vocabulary of publication types for every source.
TYPE_LABELS = {
    "article": "Journal article", "review": "Review", "book-chapter": "Book chapter", "book": "Book",
    "conference-paper": "Conference paper", "preprint": "Preprint", "thesis": "Thesis",
    "report": "Report", "editorial": "Editorial or letter", "other": "Other",
}
TYPE_MAP = {
    # OpenAlex
    "article": "article", "review": "review", "book-chapter": "book-chapter", "book": "book",
    "conference-paper": "conference-paper", "preprint": "preprint", "dissertation": "thesis",
    "editorial": "editorial", "letter": "editorial", "report": "report", "standard": "other",
    "reference-entry": "other", "dataset": "other", "other": "other", "libguides": "other",
    # Crossref
    "journal-article": "article", "proceedings-article": "conference-paper", "monograph": "book",
    "edited-book": "book", "reference-book": "book", "book-section": "book-chapter",
    "book-part": "book-chapter", "posted-content": "preprint", "peer-review": "skip",
    # ORCID
    "conference-abstract": "conference-paper", "conference-poster": "conference-paper",
    "conference-presentation": "conference-paper", "conference-proceedings": "conference-paper",
    "dissertation-thesis": "thesis", "magazine-article": "other", "newspaper-article": "other",
    "working-paper": "preprint", "data-set": "other", "website": "other", "lecture-speech": "other",
    "research-tool": "other", "test": "other", "translation": "other", "encyclopedia-entry": "other",
    "manual": "other", "online-resource": "other", "invention": "other", "patent": "other",
    "license": "other", "supervised-student-publication": "other", "technical-standard": "other",
    "spin-off-company": "skip", "registered-copyright": "other", "trademark": "skip",
    "artistic-performance": "other", "disclosure": "skip", "physical-object": "skip",
    "software": "other", "annotation": "skip", "conference-output": "conference-paper",
    # never shown
    "erratum": "skip", "retraction": "skip", "supplementary-materials": "skip", "paratext": "skip",
    "grant": "skip", "component": "skip",
}


def log(msg: str) -> None:
    print(f"[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}] {msg}", flush=True)


def warn(msg: str) -> None:
    """Shows as a yellow warning in the GitHub Actions run summary."""
    print(f"::warning::{msg}", flush=True)


class Http:
    """requests session with retries and a minimum gap between calls per host."""

    def __init__(self, email: str, gaps: dict[str, float] | None = None, retries: int = 4):
        self.s = requests.Session()
        retry = Retry(total=retries, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504, 520, 522, 524],
                      allowed_methods=["GET", "POST"], respect_retry_after_header=True)
        self.s.mount("https://", HTTPAdapter(max_retries=retry))
        self.s.headers["User-Agent"] = f"university-research-feed/2.0 (mailto:{email})"
        self.email = email
        self.gaps = gaps or {}
        self._last: dict[str, float] = {}

    def _wait(self, url: str) -> None:
        host = urlparse(url).netloc
        gap = self.gaps.get(host, 0.25)
        delta = time.time() - self._last.get(host, 0)
        if delta < gap:
            time.sleep(gap - delta)
        self._last[host] = time.time()

    def get(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: int = 60):
        self._wait(url)
        r = self.s.get(url, params=params, headers=headers, timeout=timeout)
        r.raise_for_status()
        return r

    def post(self, url: str, data: dict, timeout: int = 90):
        self._wait(url)
        r = self.s.post(url, data=data, timeout=timeout)
        r.raise_for_status()
        return r


# ----------------------------------------------------------------------------- text
def inline_html_from_markup(s: str) -> str:
    """Keep only <i>, <b>, <sup>, <sub> from an HTML/JATS string; escape everything else."""
    if not s:
        return ""
    s = re.sub(r"</?jats:", "<", s.replace("</jats:", "</"))  # normalise JATS prefixes
    s = re.sub(r"<(/?)(?:italic|em)>", r"<\1i>", s)
    s = re.sub(r"<(/?)(?:bold|strong)>", r"<\1b>", s)
    parts = re.split(r"(</?(?:i|b|sup|sub)>)", s)
    out = []
    for p in parts:
        if re.fullmatch(r"</?(?:i|b|sup|sub)>", p):
            out.append(p)
        else:
            out.append(html.escape(html.unescape(re.sub(r"<[^>]+>", " ", p)), quote=False))
    return re.sub(r"\s+", " ", "".join(out)).strip()


def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "de", "for", "in", "of", "on", "or", "the", "to",
               "with", "y", "et", "und"}


def smart_title(s: str) -> str:
    """PubMed stores journal names in sentence case ("Future science OA"); show them in title case."""
    if not s or ARABIC_RE.search(s):
        return s or ""
    words = s.split(" ")
    out = []
    for i, w in enumerate(words):
        core = w.strip("(),.:;")
        if i and core.lower() in SMALL_WORDS:
            out.append(w.lower())
        elif core.islower():
            out.append(w.replace(core, core[:1].upper() + core[1:], 1))
        else:
            out.append(w)
    return " ".join(out)


def detect_lang(title: str, declared: str | None) -> str:
    """Script of the title wins: OpenAlex marks English papers in Arabic journals as Arabic."""
    declared = LANG3.get((declared or "").lower(), (declared or "").lower()[:2]) or ""
    letters = [c for c in title if c.isalpha()]
    if letters:
        arabic = sum(1 for c in letters if ARABIC_RE.match(c)) / len(letters)
        if arabic > 0.3:
            return "ar"
        if declared == "ar":
            return "en"
    return declared or "en"


# ----------------------------------------------------------------------------- dates
def date_parts(y, m=0, d=0) -> dict | None:
    try:
        y = int(y)
    except (TypeError, ValueError):
        return None
    try:
        m = int(m or 0)
    except ValueError:
        m = MONTHS.get(str(m)[:3].title(), 0)
    try:
        d = int(d or 0)
    except ValueError:
        d = 0
    return {"year": y, "month": m, "day": d}


def iso_to_parts(s: str | None) -> dict | None:
    if not s:
        return None
    m = re.match(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", s)
    return date_parts(m.group(1), m.group(2), m.group(3)) if m else None


def date_label(d: dict | None) -> str:
    if not d:
        return ""
    parts = [str(d["year"])]
    if d.get("month"):
        parts.append(MONTH_NAMES[d["month"]])
        if d.get("day"):
            parts.append(str(d["day"]))
    return " ".join(parts)


def date_key(d: dict | None) -> str:
    if not d:
        return "0000-00-00"
    return f"{d['year']:04d}-{max(d.get('month', 0), 1):02d}-{max(d.get('day', 0), 1):02d}"


def is_future(d: dict | None, today: dt.date | None = None) -> bool:
    """True when a date has not arrived yet in the UAE, judged only on the parts that are given
    (so "2026 Dec" is fine all through December 2026)."""
    if not d or not d.get("year"):
        return False
    t = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=4))).date()
    now, given = (t.year, t.month, t.day), [d["year"]]
    if d.get("month"):
        given.append(d["month"])
        if d.get("day"):
            given.append(d["day"])
    return tuple(given) > now[:len(given)]


def known_date(*dates, today: dt.date | None = None) -> dict | None:
    """The first date that is given and has already arrived. Sources do carry future ones: typing
    slips on ORCID, or the print issue a paper will join months after it went online."""
    return next((d for d in dates if d and not is_future(d, today)), None)


# ----------------------------------------------------------------------------- identifiers
def norm_doi(s: str | None) -> str:
    if not s:
        return ""
    s = s.strip()
    s = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    return s.lower() if s.startswith("10.") else ""


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def title_key(title: str, year) -> str:
    t = re.sub(r"[^\w]+", "", fold(title or ""))[:90]
    return f"{t}|{year or ''}" if t else ""


def name_key(family: str, given: str) -> str:
    """'Rezallah' + 'Nader Nabil Fouad' -> 'rezallah n'. Used to match the same person across sources."""
    fam = re.sub(r"[^\w]+", "", fold(family or "").split(" ")[-1]) if family else ""
    g = fold(given or "").strip()[:1]
    return f"{fam} {g}".strip()


def split_name(full: str) -> tuple[str, str]:
    parts = (full or "").strip().split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[-1], " ".join(parts[:-1])


def person(given: str, family: str, affiliations=None, orcid: str = "", collective: str = "") -> dict:
    if collective:
        return {"name": collective, "short": collective, "given": "", "family": collective, "collective": True,
                "affiliations": affiliations or [], "orcid": "", "home": False}
    given, family = (given or "").strip(), (family or "").strip()
    if given.islower() or family.islower():  # "mohamed elbadawi" -> "Mohamed Elbadawi"
        given, family = given.title(), family.title()
    initials = "".join(p[0] for p in re.split(r"[\s\-]+", given) if p and p[0].isalpha())
    full = f"{given} {family}".strip()
    arabic = bool(ARABIC_RE.search(full))  # Arabic names have no initials convention: keep them whole
    return {
        "name": full,
        "short": full if arabic else (f"{family} {initials}".strip() if family else given),
        "given": given, "family": family, "collective": False,
        "affiliations": [a for a in (affiliations or []) if a],
        "orcid": re.sub(r"^https?://orcid\.org/", "", orcid or ""),
        "home": False,
    }


def short_hash(s: str, n: int = 10) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:n]


def new_record(source: str) -> dict:
    """The one record shape every source produces. Empty values are filled from other sources on merge."""
    return {
        "source": source, "pmid": "", "doi": "", "pmcid": "", "openalex": "", "orcid_put": "",
        "title": "", "title_html": "", "abstract": [], "authors": [], "investigators": [],
        "journal": "", "journal_abbr": "", "issn": "", "publisher": "", "volume": "", "issue": "", "pages": "",
        "pub_date": None, "epub_date": None, "entrez_date": None, "status": "", "pub_types": [],
        "type": "", "keywords": [], "mesh": [], "language": "", "topic": {}, "cited_by": None,
        "oa_url": "", "url": "", "license": "", "home_keys": [], "college_hint": [],
    }

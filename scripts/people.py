"""Who is who: groups the different spellings of each university author into one person, so that
counts and rankings per author are right.

The same person can appear as "Zainab Al Ghurabli", "Dr Zainab Al Gurabli", "AL GHURABLI, Zainab" or in
Arabic, with one ORCID iD, several, or none; and sources sometimes attach an iD to a co-author. So:
  1. an ORCID iD counts only when the name on the paper fits the name on that profile;
  2. a name without an iD joins the one person with the same first and last name, if there is exactly one;
  3. two iDs with the same name stay apart, unless both profiles name the university as employer;
  4. `people` in config.yml settles what cannot be decided safely by rule (checked by hand).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from common import ARABIC_RE, fold, short_hash

TITLES = re.compile(r"\b(dr|prof|professor|phd|ph\.d|mr|mrs|ms|cpa|assoc|asst|eng)\b\.?|^\s*د\s*[.\s]|الدكتور", re.I)
PREFIX = {"al", "el", "abu", "abd", "bin", "bani", "ben", "de"}
AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ی": "ي", "ة": "ه", "ک": "ك", "ـ": None})


def tokens(name: str) -> list[str]:
    """Comparable words of a name: no titles, accents or punctuation; "Al Ghurabli" = "Alghurabli"."""
    n = re.sub(r"\(.*?\)", " ", name or "")
    n = re.sub(r",\s*(ph\.?d|cpa).*$", "", n, flags=re.I)
    if n.count(",") == 1:  # "Khadragy, Saada"
        last, first = n.split(",")
        n = f"{first} {last}"
    n = TITLES.sub(" ", fold(n)).translate(AR_FOLD)
    words = [w for w in re.split(r"[^\w]+", n) if w]
    out, i = [], 0
    while i < len(words):
        if words[i] in PREFIX and i + 1 < len(words):
            out.append(words[i] + words[i + 1])
            i += 2
        else:
            out.append(words[i])
            i += 1
    return out


def key(name: str) -> str:
    """First and last name. Spellings of the article (Al/El/none) are treated alike."""
    t = tokens(name)
    if not t:
        return ""
    last = re.sub(r"^(al|el)(?=\w{4})", "", t[-1])
    return f"{t[0]} {last}" if len(t) > 1 else t[0]


def fits(name: str, ref: str) -> bool:
    """Could these be the same person? One word of the names must be (nearly) the same. Names in
    different scripts cannot be compared, so they are given the benefit of the doubt."""
    if bool(ARABIC_RE.search(name)) != bool(ARABIC_RE.search(ref)):
        return True
    a, b = [t for t in tokens(name) if len(t) > 1], [t for t in tokens(ref) if len(t) > 1]
    return not a or not b or any(SequenceMatcher(None, x, y).ratio() >= 0.8 for x in a for y in b)


def tidy(name: str) -> str:
    """Display form: no titles or degrees, no capitals-only surnames."""
    n = re.sub(r",\s*(ph\.?d|cpa).*$", "", name, flags=re.I)
    if n.count(",") == 1:
        last, first = n.split(",")
        n = f"{first} {last}"
    n = re.sub(r"^\s*(?:(?:dr|prof|professor|mr|mrs|ms)\b[./\s]*)+", "", n, flags=re.I)
    n = re.sub(r"[^\w\s.'’\-]", " ", n)
    words = [w.capitalize() if len(w) > 2 and (w.isupper() or w.islower()) and not ARABIC_RE.search(w) else w
             for w in n.split()]
    return re.sub(r"\bAL(?=[a-z])", "Al", " ".join(words)).strip(" -")


def identify(recs: list[dict], profiles: dict, people_cfg: list[dict] | None = None) -> dict:
    """Sets a["pid"] on every university author and returns {pid: {"name", "orcids", "names"}}."""
    staff = {o for o, p in profiles.items() if p.get("windows")}
    seen: dict[str, Counter] = defaultdict(Counter)
    spots = []
    for r in recs:
        for a in r["authors"] + r["investigators"]:
            if a.get("home"):
                spots.append(a)
                if a.get("orcid"):
                    seen[a["orcid"]][a["name"]] += 1

    fixed_name, fixed_orcid = {}, {}
    for i, c in enumerate(people_cfg or []):
        for n in [c["name"]] + list(c.get("also") or []):
            fixed_name[" ".join(tokens(n))] = i
        for o in c.get("orcid") or []:
            fixed_orcid[o] = i

    profile = {}  # the name each iD belongs to
    for o, names in seen.items():
        p = profiles.get(o) or {}
        profile[o] = f"{p.get('given', '')} {p.get('family', '')}".strip() or names.most_common(1)[0][0]

    owners: dict[str, set] = defaultdict(set)
    group_of = {}
    for o in sorted(seen, key=lambda o: (o not in staff, -sum(seen[o].values()), o)):
        if o in fixed_orcid:
            group_of[o] = ("cfg", fixed_orcid[o])
        else:
            ks = Counter(key(n) for n, c in seen[o].items() for _ in range(c) if fits(n, profile[o]))
            ks[key(profile[o])] += 1
            same = {g for k in ks for g in owners[k] if g[0] == "orcid" and o in staff and g[1] in staff}
            group_of[o] = sorted(same)[0] if same else ("orcid", o)
        for n in [profile[o]] + [n for n in seen[o] if fits(n, profile[o])]:
            owners[key(n)].add(group_of[o])
    for n, i in fixed_name.items():
        owners[key(n)].add(("cfg", i))

    groups = defaultdict(list)
    for a in spots:
        o, full = a.get("orcid"), " ".join(tokens(a["name"]))
        if full in fixed_name:
            g = ("cfg", fixed_name[full])
        elif o and fits(a["name"], profile[o]):
            g = group_of[o]
        else:
            who = owners.get(key(a["name"]), set())
            g = next(iter(who)) if len(who) == 1 else ("name", key(a["name"]))
        groups[g].append(a)

    out = {}
    for g, members in groups.items():
        names = Counter(m["name"] for m in members)
        if g[0] == "cfg":
            name, pid = people_cfg[g[1]]["name"], "p-" + short_hash(people_cfg[g[1]]["name"].lower(), 8)
        else:
            latin = {n: c for n, c in names.items() if not ARABIC_RE.search(n)} or names
            # the most used spelling, but a full first name rather than an initial ("Mesaf", not "M")
            name = tidy(max(latin, key=lambda n: (len((tokens(n) or [""])[0]) > 1 and len(tokens(n)) > 1,
                                                  latin[n], -len(n), n)))
            pid = g[1] if g[0] == "orcid" else "p-" + short_hash(g[1], 8)
        for m in members:
            m["pid"] = pid
        out[pid] = {"name": name, "names": dict(names),
                    "orcids": sorted({m["orcid"] for m in members if m.get("orcid") and fits(m["name"], profile[m["orcid"]])})}
    return out

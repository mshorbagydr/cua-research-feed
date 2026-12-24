# CUA Research Outcome Page

A self-updating web page that lists research published by City University Ajman (CUA) faculty.
Every night a GitHub Actions job collects new publications, merges duplicates and rebuilds a static
site on GitHub Pages, with no one touching it. The official CUA website will embed it later.

Started in a claude.ai chat on 16 Dec 2026. The full record of that chat, with every decision and
finding, is in `docs/chat-history.md`. Read it before changing scope or sources.

## What has been decided
- **University:** City University Ajman (switched from GMU). ROR ID `00zb4qh40`. The name and
  former/Arabic names live in one settings file (`config.yml`).
- **Sources:** PubMed + OpenAlex (backbone, needs a free API key) + Crossref + ORCID (CUA staff found
  automatically by affiliation) + a Google Form for faculty to submit missing work (mainly Arabic).
  Arabic subscription databases (Dar Almandumah, e-Marefa, Al Manhal, ARCIF), Scopus/WoS and Google
  Scholar are **not** automatic feeds: manual checks only.
- **Duplicates** merged across sources by DOI / PMID, keeping the best details from each.
- **CUA author check** per author affiliation, English or Arabic, incl. former names; reject
  look-alikes like "City University of London".
- **Each paper:** title, abstract, authors (CUA highlighted), full citation, DOI/PMID/PMCID, figure
  (open-licence only) or generated branded cover, Read on PubMed, Share on LinkedIn, Copy LinkedIn
  post, RIS/BibTeX, its own page with LinkedIn preview tags.
- **Filters:** college (six current colleges + the former College of Pharmacy), discipline, publication type, language, year, free
  full text, reviews; sort incl. "most cited". "New" badge, per-year chart, headline counts.
- **Arabic:** language detected from the title's script (OpenAlex mislabels some); RTL display in a
  proper Arabic typeface, also on cover images.
- **Branding from cu.ac.ae:** orange `#f17c0e`, charcoal `#1f1f1f`, CUA greys, Montserrat, square
  corners, thin orange rules, white header. Official logo downloaded on first run.
- **Embedding:** widget (script), iframe, filtered links (`?college=...`), JSON + RSS feeds. May move
  to research.cu.ac.ae later.
- **Reliability:** a failed source keeps its previous results; if all fail, GitHub e-mails and the
  old site stays up.

## Code layout
- `config.yml`: the only file normally edited (names, ROR/OpenAlex IDs, affiliation regex, brand
  colours, colleges + discipline regexes, sources on/off, ORCID include/exclude, fetch limits,
  `base_url`, `contact_email`).
- `scripts/build.py`: nightly entry point (collect → merge → images → site into `_site/`).
  `scripts/src_{pubmed,openalex,crossref,orcid,sheet}.py`: one per source. `scripts/merge.py`:
  CUA-author recognition and de-duplication. `scripts/common.py`: shared helpers.
- `templates/` (Jinja2) and `assets/` (site.css, site.js, embed.js widget, fonts).
- `data/`: state kept between nights (caches, images, first-seen dates, logo); committed by the
  workflow. `data/submissions.csv` = pre-approved manual entries.
- `tests/test_build.py` (29 offline tests) with real sample records in `tests/fixtures/`.
- `.github/workflows/nightly.yml`: cron 22:17 UTC (02:17 UAE), also on manual run and on pushes to
  config/templates/assets/scripts; deploys to GitHub Pages (Python 3.12 there).
- `README.md`: user-facing guide, including the "Tonight" go-live steps and the Google Form setup.
- `docs/`: `chat-history.md` (origin chat), `original/cua-research-feed.zip` (as delivered),
  `previews/`.

## Running locally (this Mac)
- A virtualenv is at `.venv/` (git-ignored); the Mac's Python is 3.9.6, GitHub uses 3.12.
- Tests: `.venv/bin/python tests/test_build.py`
- Offline build from fixtures: `.venv/bin/python scripts/build.py --fixtures`
- Live build: `OPENALEX_API_KEY=... .venv/bin/python scripts/build.py`
- Preview: `.venv/bin/python -m http.server 8417 --bind 127.0.0.1 --directory _site`, then open
  http://127.0.0.1:8417/. Start it from the shell: the app's preview launcher is blocked by macOS
  privacy rules for this Documents folder.

## Where it stands (17 Dec 2026)
- Moved from the chat into this folder. On this Mac: all tests pass and the fixture build works
  (12 records → 10 publications; branding, filters and Arabic render correctly).
- **Live since 17 Dec 2026.** First full run (all sources OK): PubMed 129, OpenAlex 810, Crossref
  125, ORCID 825 works from 158 staff profiles → 1,181 unique publications, 476 CUA authors,
  537 free full text, 4 languages. Build ~3 min. Nightly at 02:17 UAE.
- Fixed on GitHub: works sharing a title with no DOI/PMID crashed the build (duplicate slug);
  `unique_slug()` in build.py now adds a stable suffix (test `test_unique_slugs`).
- Data spot-check (17 Dec), fixed: missing Crossref subtitles on book chapters (38 completed;
  `subtitles.json` cache, ≤150 look-ups/night); ORCID no-DOI copies one year off now merge;
  OpenAlex institution links need a hint in the affiliation text (`link_confirm_pattern`; removed a
  Brazilian "CUCA" paper); front matter dropped (`exclude_titles`). 1,181 → 1,173 works (live on GitHub). Colleges filled (17 Dec): 553 → 226 works with no college. A former **College of Pharmacy** was added at the user's request (listed first in config so "Pharmacy … Management" isn't Business; 29 works). A paper with no college in its own affiliation text takes its CUA authors' ORCID departments (by ORCID iD, else unique surname + initial: `person_colleges()` in build.py); department-only affiliations ("Department of Pediatric Dentistry, City University Ajman") and the "Collage of" typo are read; odd department names are mapped in `college_aliases` (config.yml). A paper's college = its CUA authors' colleges, not its topic.
- Covers (17 Dec, user feedback): generated covers now have one theme per college (illustration + accent colour in `scripts/covers.py`; colours in `site.cover_themes`, `cover:` per college and discipline in config.yml); works without a college use their discipline's theme. Text enlarged (title 44–64 px, venue 28, meta 25, college chip). `COVER_VERSION` in build.py forces a redraw of all covers (~100 MB of images committed per full redraw). Real open-access figures still take priority.
- Wrong dates (24 Dec 2026, user report): an ORCID entry typed as 5 Oct 2027 (journal: 5 Oct 2026) was published as is. Now `is_future()`/`known_date()` (common.py) keep any date still to come off the site: `merge_group()` prefers another source's real date, `enrich()` falls back to the online date, else "Date to be confirmed" (no year) plus a warning in the Actions log. `corrections:` in config.yml holds hand-checked details for one paper, matched by DOI, PMID or ORCID `iD:put-code`; the page address stays the same. Wrong dates in the *past* cannot be detected: 193 works come only from ORCID with no DOI.
- ORCID-only works (24 Dec 2026, user decision): a work found only through a staff ORCID profile is left out when the article gives every such author another affiliation (`published_elsewhere()` in merge.py; loose CUA spellings in `orcid_affiliation_hint`, config.yml). Second copies on the same ORCID profile (older DOI, no affiliations) go too (`drop_published_elsewhere()`). Removed 118 (1,191 → 1,073), 40 of them by Ajit Danti (no CUA start date on ORCID); list in `docs/removed-other-affiliation-2026-12-24.csv`. About 250 ORCID works with no affiliation to check (mostly no DOI) stay. A faculty submission overrides the rule.
- Rankings page (24 Dec 2026, user request): `rankings.html` + `rankings.json`, drawn by `assets/rankings.js` from numbers worked out in `scripts/rankings.py` (publications, citations, h-index, highly cited, citations per paper, free full text, first author; all years / 5 years / this year; colleges and authors). Copies of a work (same title + same CUA author) count once, retracted works are left out; averages need ≥5 works; "highly cited" = OpenAlex top 10% for field/type/year AND ≥10 citations. `scripts/people.py` joins name spellings into persons (471 spellings → 266 people); cases that rules cannot settle are listed by hand under `people:` in config.yml. Cards carry `data-people`; `?author=<id>` filters the list. DOI look-ups are now re-read weekly (`doi_refresh_days`) so citations do not go stale. Not offered on purpose: impact factor/quartiles (licensed) and per-head figures (no staff numbers).
- Known, left as is (need the user's call): 6 papers dated 2003–2009 (SSRN uploads by H. S. Anant
  with a CUA affiliation; face-recognition papers by A. Danti) probably predate CUA employment;
  a few works exist under two DOIs (e.g. Journal of Posthumanism reissues, SEEJPH 10.11576 vs
  10.56801); 2 Indonesian-language papers genuinely list a CUA author.
- Actions warn that Node 20 actions are deprecated (checkout@v4 etc.): bump versions when convenient.
- Workflow commits data to `main` nightly: always `git pull --rebase` before editing here.
- ORCID reader is the least tested part. ORCID profiles without a CUA start date count all works.
- GitHub: **public** repo https://github.com/mshorbagydr/cua-research-feed (public because GitHub
  Pages on a private repo needs a paid plan). Site: https://mshorbagydr.github.io/cua-research-feed/.
  Pages source = GitHub Actions; workflow permissions = read and write. `base_url` is set.
- `docs/` is git-ignored on purpose (chat record, original zip, previews stay on this Mac only).
- GitHub CLI is at `~/.local/bin/gh` (not on PATH by default), signed in as mshorbagydr; git
  commits use the account's noreply e-mail.
- `contact_email` is still the placeholder (user's choice): replace with the Research Office address.
- The user adds secrets (OPENALEX_API_KEY) themselves; Claude does not type API keys.

## Next steps
1. Replace the placeholder `contact_email` in `config.yml` with the Research Office address.
2. Decide on pre-CUA works (e.g. a minimum year, or ORCID `exclude`/`include` dates in config).
3. Optional: faculty Google Form (README), `NCBI_API_KEY` secret.
4. Later: embed on cu.ac.ae (integrate.html), custom domain research.cu.ac.ae.

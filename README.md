# CUA Research Feed

A website listing every publication by City University Ajman authors, in any language and any discipline. It updates itself every night, with no one touching it, and is styled after cu.ac.ae (Montserrat, CUA orange and charcoal, official logo).

## What it collects, every night

| Source | What it adds | Needs |
|---|---|---|
| **PubMed** | Health and dental papers, structured abstracts, "Read on PubMed" links | nothing (optional free NCBI key) |
| **OpenAlex** | The backbone: about 800 CUA works across business, law, media, IT, humanities, including Arabic papers, book chapters and conference papers | free API key → secret `OPENALEX_API_KEY` |
| **Crossref** | New papers in the weeks before the indexes catch up | nothing |
| **ORCID** | Finds staff who list CUA as employer (about 160 profiles mention CUA) and adds works from their time at CUA, including Arabic and local journals no index covers | nothing |
| **Faculty submissions** | Anything still missing, via a Google Form or `data/submissions.csv` | optional |

The same paper found in several sources is merged into one entry by DOI, PMID, OpenAlex ID or title, and each detail is taken from the best source. CUA authors are recognised from their own affiliation in English or Arabic, including the former name "City University College of Ajman" / "كلية المدينة الجامعية بعجمان". Look-alikes such as "City University of London" are rejected.

Visitors can search and filter by **college**, **discipline**, **publication type**, **language**, year, free full text and reviews, and sort by date, citations or journal. Each paper has its own page with its LinkedIn preview picture, full citation (RIS/BibTeX), identifiers, citation count and the sources it was found in. Arabic titles and abstracts display right-to-left in Noto Naskh Arabic.

If one source is down for a night, its previous results are kept and a warning appears in the run summary. If every source fails, the run stops, GitHub e-mails you, and yesterday's site stays online.

---

## Tonight: getting it live (about 30 minutes)

**You need:** the Mac, this folder, and a web browser.

### 1. Free accounts and keys (10 min)
1. **GitHub:** sign up at github.com. An account in the Research Office's name is best, so it doesn't depend on one person.
2. **OpenAlex key:** sign up at openalex.org, then copy your key from openalex.org/settings/api. It's free and the nightly run uses well under 1% of the free allowance.
3. *(Optional)* NCBI key: ncbi.nlm.nih.gov → sign in → Account settings → API Key Management.

### 2. Put the folder on the Mac and connect it to Claude
- Unzip this project into e.g. `~/Projects/cua-research-feed`.
- In the Claude desktop app, open this conversation and choose **+ → Add folder** and pick that folder. Claude can then run the local preview and the GitHub upload with you.

### 3. Preview it on the Mac (Claude can do this step)
```
cd ~/Projects/cua-research-feed
python3 -m pip install -r requirements.txt
python3 tests/test_build.py
python3 scripts/build.py --fixtures       # builds from the sample records, no internet
open _site/index.html
```
Or do a **live run** on the Mac with every source:
```
OPENALEX_API_KEY=your-key python3 scripts/build.py
open _site/index.html
```

### 4. Create the GitHub repository and upload
- On github.com: **New repository** → name `cua-research-feed` → **Public** → Create.
- Upload: either drag the files in (**Add file → Upload files**, then add `.github/workflows/nightly.yml` with **Create new file** if the hidden `.github` folder doesn't come along), or let Claude push it from the Mac with `git`. You sign in to GitHub yourself when asked.

### 5. Three settings on GitHub
1. **Settings → Pages → Source: GitHub Actions**
2. **Settings → Actions → General → Workflow permissions: Read and write** → Save
3. **Settings → Secrets and variables → Actions → New repository secret:** name `OPENALEX_API_KEY`, paste the key (and `NCBI_API_KEY` if you have one)

### 6. Two lines in `config.yml`
- `base_url: "https://YOUR-GITHUB-USERNAME.github.io/cua-research-feed"`
- `contact_email:` the Research Office address

### 7. First run
**Actions → Nightly research update → Run workflow.** The first run takes about 10–20 minutes, then the site address appears in the run summary. From then on it runs every night at about 02:17 UAE time.

---

## Faculty submission form (optional, recommended for Arabic and local publications)
1. Create a Google Form with these questions (wording is flexible, but keep the key word):
   **Title** · **All authors** (separated by `;`) · **CUA authors** · **College** · **Journal or publisher** · **Year** · Volume · Issue · Pages · **DOI** · Link · **Language** · **Type** (journal article, book, book chapter, conference paper…) · Abstract
2. In the linked response sheet, add a column **Approved**. The Research Office types `yes` to publish a row.
3. **File → Share → Publish to web →** choose the responses sheet, format **CSV** → copy the link into `config.yml` → `sources.submissions.csv_url`.

Entries with a DOI are completed automatically from OpenAlex/Crossref. Entries without one appear as submitted. You can also type entries straight into `data/submissions.csv` on GitHub; those are treated as already approved.

## Putting it on the official CUA website
The published site has a page **For the web team** (`integrate.html`) with copy-paste code:
- **Widget:** two lines, e.g. only the College of Law's papers, or only Arabic papers (`data-language="ar"`), in CUA orange.
- **Iframe:** for systems that don't allow scripts.
- **Filtered links:** e.g. `.../?college=College%20of%20Dentistry&type=book-chapter`.
- **publications.json** and **feed.xml** (RSS).

**Own address:** to serve it as e.g. `research.cu.ac.ae`, ask IT for a CNAME record pointing to `YOUR-GITHUB-USERNAME.github.io`, enter it under Settings → Pages → Custom domain, and update `base_url`.

## Adjusting
Everything is in `config.yml`: university names and patterns, brand colours (taken from cu.ac.ae's design tokens), the colleges (six current, plus the former College of Pharmacy) and how they are recognised, disciplines, sources on or off, ORCID include/exclude lists, and nightly limits.

## Files
```
config.yml                 settings
scripts/build.py           nightly run: collect, merge, images, website
scripts/src_*.py           one file per source (PubMed, OpenAlex, Crossref, ORCID, sheet)
scripts/merge.py           recognising CUA authors, merging duplicates
templates/, assets/        page design (CUA brand), fonts, widget (embed.js)
data/                      saved between nights: caches, images, first-seen dates, logo
tests/                     self-test and real sample records
.github/workflows/         the nightly schedule
```

## Notes and limits
- Coverage depends on authors writing the university's name in their affiliation, and on ORCID profiles being kept up to date. Asking all faculty to (1) use one standard affiliation line in English and Arabic, and (2) keep an ORCID iD with CUA as employer, will improve completeness more than anything else.
- ORCID works count from the start date of the CUA employment on the profile until one year after it ends. Profiles without a start date count everything; settings in `config.yml` (`sources.orcid.include`) can fix a person's dates or college.
- A work found only on a staff member's ORCID profile is left out when the article itself gives that author another affiliation. If it should be listed anyway, add it as a faculty submission.
- **Rankings page** (`rankings.html`): recalculated nightly. If someone is listed twice, or two people are mixed up, add or correct their line under `people` in `config.yml` (other spellings go in `also`).
- A publication date that is still in the future is never shown (typing slips on ORCID, coming print issues). If a source has wrong details for one paper, add a checked entry under `corrections` in `config.yml`.
- Scopus and Web of Science are not included: they need institutional licences and their terms restrict public display.
- Fonts: Montserrat, Noto Naskh Arabic (SIL Open Font License), DejaVu Sans (fallback for Greek and other symbols on cover images).
- Abstracts are shown as PubMed, OpenAlex and Crossref provide them; copyright stays with the publishers and authors.

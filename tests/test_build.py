"""Self-test. Run with:  python tests/test_build.py   (or python -m pytest tests)"""
import datetime as dt
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402
import merge as M  # noqa: E402
import src_crossref  # noqa: E402
import src_openalex  # noqa: E402
import src_orcid  # noqa: E402
import src_sheet  # noqa: E402
from common import date_parts, detect_lang, is_future, norm_doi, person, smart_title  # noqa: E402

CFG = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
PAT = re.compile(CFG["university"]["affiliation_pattern"], re.I)
AR = CFG["university"]["arabic_colleges"]
INST = CFG["university"]["openalex_id"]


def pubmed():
    root = ET.parse(FIX / "pubmed.xml").getroot()
    return {r["pmid"]: r for r in (build.parse_article(e) for e in root.findall("PubmedArticle"))}


def openalex():
    return [src_openalex.to_record(w, INST) for w in json.loads((FIX / "openalex.json").read_text())["results"]]


def crossref():
    return [src_crossref.to_record(i) for i in json.loads((FIX / "crossref.json").read_text())["items"]]


# --------------------------------------------------------------------------- recognising the university
def test_name_pattern():
    yes = ["City University Ajman, Ajman, UAE", "College of Pharmacy, City University College of Ajman",
           "City University, Ajman, UAE", "جامعة المدينة عجمان", "كلية المدينة الجامعية بعجمان"]
    no = ["City University of London", "Ajman University, Ajman, UAE", "City University, Dhaka, Bangladesh"]
    assert all(PAT.search(s) for s in yes)
    assert not any(PAT.search(s) for s in no)


def test_false_match_is_rejected():
    xml = """<PubmedArticle><MedlineCitation><PMID>1</PMID><Article><Journal><Title>T</Title>
      <JournalIssue><PubDate><Year>2026</Year></PubDate></JournalIssue></Journal><ArticleTitle>X</ArticleTitle>
      <AuthorList>
        <Author><LastName>A</LastName><AffiliationInfo><Affiliation>City University of London, UK.</Affiliation></AffiliationInfo></Author>
        <Author><LastName>B</LastName><AffiliationInfo><Affiliation>Ajman University, Ajman, UAE.</Affiliation></AffiliationInfo></Author>
      </AuthorList></Article></MedlineCitation><PubmedData/></PubmedArticle>"""
    assert not M.mark_university(build.parse_article(ET.fromstring(xml)), PAT, AR)


def test_pubmed_records_and_colleges():
    recs = pubmed()
    for r in recs.values():
        assert M.mark_university(r, PAT, AR), r["pmid"]
    r = recs["42813675"]
    assert r["college_hint"] == ["College of Dentistry", "College of Humanities"]
    assert [a["name"] for a in r["authors"] if a["home"]] == ["Majd M Masadeh", "Yassen Alfoteih", "Bayan Tiba"]
    assert recs["43172700"]["type"] == "review"


def test_arabic_college_name():
    assert M.find_colleges("قسم إدارة الموارد البشرية، كلية إدارة الأعمال ، جامعة المدينة عجمان", AR) == \
        ["College of Business"]


# --------------------------------------------------------------------------- sources
def test_openalex_parsing():
    recs = {r["openalex"]: r for r in openalex()}
    r = recs["W7214981538"]
    assert r["pmid"] == "42813675" and r["pmcid"] == "PMC13641625" and r["doi"] == "10.1080/20565623.2026.2737234"
    assert r["authors"][0]["inst_home"] and not r["authors"][1]["inst_home"]
    z = recs["W4380201033"]
    assert z["volume"] == "" and z["pages"] == ""            # OpenAlex "0" placeholders dropped
    assert z["authors"][0]["name"] == "Mohamed Elbadawi"     # lower-case names capitalised
    assert recs["W4407076432"]["pub_date"]["month"] == 0     # 1 January treated as year only
    assert src_openalex.abstract_from_index({"world": [1], "Hello": [0]}) == "Hello world"


def test_crossref_parsing():
    a, b = crossref()
    assert a["doi"] == "10.3390/oral6060163" and a["type"] == "article" and a["volume"] == "6"
    assert "Schneiderian" in a["abstract"][0]["text"] and "<jats" not in a["abstract"][0]["html"]
    assert b["type"] == "book-chapter" and b["journal"].startswith("AI-Driven Sustainability")
    assert M.mark_university(b, PAT, AR)


def test_language_detection():
    assert detect_lang("دور التمكين النفسي في تحقيق", "ar") == "ar"
    assert detect_lang("Adoption of AI in Talent Acquisition", "ar") == "en"   # English paper, Arabic journal
    assert detect_lang("Effet du traitement", "fre") == "fr"


def test_orcid_works_window():
    data = {"group": [
        {"work-summary": [{"put-code": 1, "title": {"title": {"value": "Inside the window"}}, "type": "journal-article",
                           "publication-date": {"year": {"value": "2022"}}, "journal-title": {"value": "J"},
                           "external-ids": {"external-id": [{"external-id-type": "doi",
                                                             "external-id-value": "10.1/ABC"}]}}]},
        {"work-summary": [{"put-code": 2, "title": {"title": {"value": "Before joining"}}, "type": "journal-article",
                           "publication-date": {"year": {"value": "2012"}}}]}]}

    class H:
        def get(self, url, params=None, headers=None):
            class R:
                def json(self_inner):
                    return data
            return R()
    info = {"given": "Sara", "family": "Khan", "windows": [[2019, 9999]], "college": "College of Law"}
    out = src_orcid.works(H(), "0000-0001-2345-6789", info)
    assert [r["title"] for r in out] == ["Inside the window"]
    assert out[0]["doi"] == "10.1/abc" and out[0]["authors"][0]["home"] and out[0]["college_hint"] == ["College of Law"]


def test_employment_window():
    data = {"affiliation-group": [{"summaries": [{"employment-summary": {
        "department-name": "College of Law", "start-date": {"year": {"value": "2019"}}, "end-date": None,
        "organization": {"name": "City University Ajman",
                         "disambiguated-organization": {"disambiguated-organization-identifier": "https://ror.org/00zb4qh40"}}}}]},
        {"summaries": [{"employment-summary": {"organization": {"name": "Another University"},
                                               "start-date": {"year": {"value": "2010"}}}}]}]}

    class H:
        def get(self, url, params=None, headers=None):
            class R:
                def json(self_inner):
                    return data
            return R()
    windows, college = src_orcid.employment_windows(H(), "x", PAT, "https://ror.org/00zb4qh40")
    assert windows == [[2019, 9999]] and college == "College of Law"


def test_sheet_parsing():
    csv_text = ("Timestamp,Email address,Title of the work,All authors,CUA authors,College,Journal or publisher,Year,"
                "DOI,Language,Type of work,Approved\n"
                '1/1/2026,a@b.c,"عنوان البحث",سارة خان; أحمد علي,سارة خان,College of Law,مجلة,2025,,Arabic,Journal article,yes\n'
                "1/1/2026,a@b.c,Not yet checked,X Y,X Y,College of Media,J,2025,,English,Book chapter,\n")
    recs = src_sheet.parse(csv_text, require_approval=True)
    assert len(recs) == 1 and recs[0]["language"] == "ar" and recs[0]["pub_date"]["year"] == 2025
    assert [a["home"] for a in recs[0]["authors"]] == [True, False]


# --------------------------------------------------------------------------- merging
def test_merge_pubmed_with_openalex():
    recs = list(pubmed().values()) + openalex() + crossref()
    for r in recs:
        M.mark_university(r, PAT, AR)
    merged = [M.merge_group(g) for g in M.cluster(recs)]
    assert len(merged) == 10                                   # 12 records, 2 duplicates
    m = next(x for x in merged if x["doi"] == "10.1080/20565623.2026.2737234")
    assert m["sources"] == ["PubMed", "OpenAlex"]
    assert len(m["abstract"]) == 6                             # PubMed's structured abstract kept
    assert m["cited_by"] == 1 and m["pmcid"] == "PMC13641625"
    tmd = next(x for x in merged if x["doi"] == "10.1055/s-0046-1829993")
    assert tmd["type"] == "review" and any(a["home"] for a in tmd["authors"])


def test_orcid_only_work_keeps_its_author():
    r = build.parse_article  # noqa
    orc = {"source": "ORCID", "doi": "10.1/x", "pmid": "", "openalex": "", "title": "Arabic local journal paper",
           "pub_date": {"year": 2024, "month": 0, "day": 0}, "authors": [dict(person("Sara", "Khan"), home=True)],
           "investigators": [], "type": "article", "language": "", "keywords": [], "mesh": [], "pub_types": [],
           "topic": {}, "abstract": [], "title_html": "", "college_hint": ["College of Law"], "home_keys": []}
    M.mark_university(orc, PAT, AR)
    m = M.merge_group([orc])
    assert m["authors"][0]["home"] and m["college_hint"] == ["College of Law"]


# --------------------------------------------------------------------------- helpers and images
def test_helpers():
    assert smart_title("Future science OA") == "Future Science OA"
    assert norm_doi("https://doi.org/10.1055/S-0046-1829993") == "10.1055/s-0046-1829993"
    assert person("", "الدرباشي خالد")["short"] == "الدرباشي خالد"


def test_openalex_link_needs_a_hint():
    confirm = re.compile(CFG["university"]["link_confirm_pattern"], re.I)

    def rec(affs):
        p = person("Ana", "Druziki", affs)
        p["inst_home"] = True
        return {"authors": [p], "investigators": []}
    assert not M.mark_university(rec(["CUCA", "Centro Universitário Campos de Andrade"]), PAT, AR, confirm)
    assert M.mark_university(rec(["City Unviersity Ajman,Ajman,United Arab Emirates"]), PAT, AR, confirm)
    assert M.mark_university(rec(["كلية المدينة الجامعية والكلية الجامعية للأم"]), PAT, AR, confirm)
    assert M.mark_university(rec([]), PAT, AR, confirm)          # blank text: trust OpenAlex
    assert M.mark_university(rec(["CUCA"]), PAT, AR)             # no check configured: as before


def test_subtitle_is_added():
    assert src_crossref.with_subtitle("Navigating the Future", "The Impact of Contactless Technology") == \
        "Navigating the Future: The Impact of Contactless Technology"
    assert src_crossref.with_subtitle("USA", "") == "USA"
    assert src_crossref.with_subtitle("A: B", "B") == "A: B"
    r = src_crossref.to_record({"DOI": "10.4018/x.ch1", "title": ["Towards Net-Zero Cities"],
                                "subtitle": ["AI Powered Strategies"], "type": "book-chapter"})
    assert r["title"] == "Towards Net-Zero Cities: AI Powered Strategies"
    # the completed title still merges with an ORCID copy that has only the main title
    r["pub_date"] = {"year": 2026}
    orcid = {"source": "ORCID", "doi": "", "title": "Towards Net-Zero Cities", "pub_date": {"year": 2026}}
    long_main = dict(r, title="Digital Twins in Biomedical Engineering: A Review",
                     title_short="Digital Twins in Biomedical Engineering")
    orcid2 = dict(orcid, title="Digital Twins in Biomedical Engineering")
    assert len(M.cluster([long_main, orcid2])) == 1


def test_orcid_copy_one_year_off_is_merged():
    t = "Does CEO Power Affect Audit Report Lag in the Gulf Cooperation Council"
    with_doi = {"source": "OpenAlex", "doi": "10.1504/gber.2024.140234", "title": t, "pub_date": {"year": 2023}}
    orcid = {"source": "ORCID", "doi": "", "title": t, "pub_date": {"year": 2024}}
    other = {"source": "OpenAlex", "doi": "10.1/other", "title": t, "pub_date": {"year": 2026}}
    groups = M.cluster([with_doi, orcid, other])
    assert sorted(len(g) for g in groups) == [1, 2]


def test_front_matter_is_dropped():
    front = re.compile(CFG["exclude_titles"], re.I)
    clean = lambda t: re.sub(r"[\W_]+", " ", t).strip()  # noqa: E731
    for t in ("Preface", "Foreword.", "Front Matter", "مقدمة", "About the Editors"):
        assert front.fullmatch(clean(t)), t
    for t in ("USA", "Preface to a theory of audit lag", "Indexing Arabic text"):
        assert not front.fullmatch(clean(t)), t


def test_colleges_from_orcid_departments():
    people = {
        "0000-0001": {"given": "Sara", "family": "Hamdan", "college": "HRM", "windows": [[2019, 9999]]},
        "0000-0002": {"given": "Omar", "family": "Saleh", "college": "Collage of Dentistry", "windows": [[2015, 9999]]},
        "0000-0003": {"given": "Omar", "family": "Saleh", "college": "College of Law", "windows": [[2020, 9999]]},
        "0000-0004": {"given": "Lina", "family": "Aziz", "college": "Quality Assurance", "windows": [[2020, 9999]]},
    }

    def paper(*authors, hint=()):
        return {"authors": [dict(a, home=True) for a in authors], "college_hint": list(hint)}
    by_id = paper({"family": "Hamdan", "given": "S.", "orcid": "0000-0001"})
    by_name = paper({"family": "Hamdan", "given": "Sara", "orcid": ""})
    ambiguous = paper({"family": "Saleh", "given": "O", "orcid": ""})          # two staff: no guess
    unclear = paper({"family": "Aziz", "given": "Lina", "orcid": "0000-0004"})
    stated = paper({"family": "Hamdan", "given": "Sara", "orcid": "0000-0001"}, hint=["College of Media"])
    assert build.person_colleges([by_id, by_name, ambiguous, unclear, stated], people, CFG) == 2
    cols = lambda r: build.own_colleges(r, CFG) or set(r["person_colleges"])  # noqa: E731
    assert cols(by_id) == cols(by_name) == {"College of Business"}
    assert cols(ambiguous) == cols(unclear) == set()
    assert cols(stated) == {"College of Media"}  # the paper's own affiliation text wins


def test_college_from_department_or_typo():
    def college_of(aff):
        p = person("A", "B", [aff])
        r = {"authors": [p], "investigators": []}
        res = [re.compile(c["match"], re.I) for c in CFG["colleges"]]
        assert M.mark_university(r, PAT, AR, None, res)
        return build.own_colleges(r, CFG)
    assert college_of("Collage of Business, City University Ajman, Ajman, UAE") == {"College of Business"}
    assert college_of("Department of Pediatric Dentistry, City University Ajman, Ajman, UAE") == {"College of Dentistry"}
    assert college_of("Scholars in Media Department, in City University Ajman – CUA, UAE") == {"College of Media"}
    assert college_of("قسم دبلوم الدراسات العليا المهني في التدريس جامعة المدينة عجمان") == {"College of Humanities"}
    assert college_of("City University Ajman, Ajman, United Arab Emirates") == set()
    assert college_of("Research Directorate, City University Ajman") == set()
    # the former College of Pharmacy, also when the affiliation names a college that no longer exists
    assert college_of("Pharmacy Department, College of Health Sciences, City University College of Ajman") == \
        {"College of Pharmacy"}
    assert college_of("Virology Research Group, College of Pharmacy, City University College of Ajman") == \
        {"College of Pharmacy"}
    # a named college still wins over words elsewhere in the department text
    assert college_of("Department of Pharmacology, College of Dentistry, City University Ajman") == \
        {"College of Dentistry"}
    # one author, two affiliations: both count
    p = person("S", "Alfoteih", ["Department of Dental Surgery, City University Ajman",
                                 "Department of General Education, City University Ajman"])
    r = {"authors": [p], "investigators": [], "college_hint": ["College of Dentistry"]}
    M.mark_university(r, PAT, AR, None, [re.compile(c["match"], re.I) for c in CFG["colleges"]])
    assert build.own_colleges(r, CFG) == {"College of Dentistry", "College of Humanities"}


def _orcid_work(**kw):
    r = src_orcid.new_record("ORCID")
    me = person("Dr. Sara", "Ahmed Mahmoud", [], "0000-0000-0000-0001")
    me["home"] = True
    r.update(title="A study of written feedback in secondary schools", journal="Journal X", authors=[me],
             orcid_put="0000-0000-0000-0001:1", url="https://orcid.org/0000-0000-0000-0001", type="article")
    r.update(kw)
    return r


def test_future_dates_are_never_shown():
    today = dt.date(2026, 12, 24)
    D = date_parts
    assert is_future(D(2027), today) and is_future(D(2027, 10, 5), today) and is_future(D(2026, 12, 25), today)
    assert not is_future(D(2026), today) and not is_future(D(2026, 12), today)
    assert not is_future(D(2026, 12, 24), today) and not is_future(None, today)
    next_year = dt.date.today().year + 2
    # nothing else to go on: no date or year anywhere, rather than a wrong one
    r = build.enrich(M.merge_group([_orcid_work(pub_date=D(next_year, 10, 5))]))
    assert (r["year"], r["date_label"], r["date_known"]) == ("", build.DATE_UNKNOWN, False)
    r.update(keywords=[], abstract_text="")
    for text in (r["citation"], r["full_citation"], r["sort_key"], build.ris(r), build.bibtex(r)):
        assert str(next_year) not in text
    assert "PY  -" not in build.ris(r)
    # another source of the same paper has the real date, even if it ranks lower
    a = _orcid_work(source="Crossref", doi="10.1/x", pub_date=D(next_year))
    b = _orcid_work(doi="10.1/x", pub_date=D(2026, 9, 30))
    r = build.enrich(M.merge_group([a, b]))
    assert (r["year"], r["date_label"]) == (2026, "2026 Sep 30")
    # a coming print issue: the online date is used, also for the year and the citation
    r = build.enrich(M.merge_group([_orcid_work(pub_date=D(next_year, 1), epub_date=D(2026, 12, 7))]))
    assert (r["year"], r["date_label"]) == (2026, "2026 Dec 7") and str(next_year) not in r["citation"]


def test_article_affiliation_beats_orcid_profile():
    hint = re.compile(CFG["university"]["orcid_affiliation_hint"], re.I)

    def left_out(*affs, home=False, source="Crossref", orcid="0000-0000-0000-0001", family="Ahmed Mahmoud"):
        a = person("Sara", family, list(affs), orcid)
        a["home"] = home
        other = _orcid_work(source=source, authors=[person("Ali", "Omar", ["University of Sfax"]), a])
        return M.published_elsewhere([_orcid_work(), other], hint)

    assert left_out("Al-Rayan National College of Health Sciences, Madinah")
    assert left_out("Al-Rayan National College", orcid="")  # recognised by name when no iD is given
    assert left_out("College of Dentistry, Ajman University, Ajman, UAE") and left_out("City University of London, UK")
    assert left_out("City University of Hong Kong")
    # kept: signed with the university, loosely spelt, unknown, author not found, or submitted by faculty
    assert not left_out("City University Ajman", home=True)
    assert not left_out("City University, UAE") and not left_out("University Ajman, College of Media , UAE")
    assert not left_out()
    assert not left_out("University of Cagliari", orcid="", family="Rossi")
    assert not left_out("Al-Rayan National College", source="Faculty submission")
    assert not M.published_elsewhere([_orcid_work()], hint)
    # two staff on one paper: only left out when both signed with another institution
    b = _orcid_work()
    b["authors"] = [person("Huda", "Saleh", [], "0000-0000-0000-0002")]
    x = _orcid_work(source="Crossref", authors=[person("Sara", "Ahmed Mahmoud", ["Qassim University"], "0000-0000-0000-0001"),
                                                person("Huda", "Saleh", [], "0000-0000-0000-0002")])
    assert not M.published_elsewhere([_orcid_work(), b, x], hint)
    # a second copy under another DOI, with no affiliations known, goes with it; other works stay
    a = person("Sara", "Ahmed Mahmoud", ["Qassim University"], "0000-0000-0000-0001")
    first = [_orcid_work(doi="10.1/new"), _orcid_work(source="Crossref", doi="10.1/new", authors=[a])]
    copy, other = [_orcid_work(doi="10.1/old")], [_orcid_work(title="Another study of learning in secondary schools")]
    assert M.drop_published_elsewhere([first, copy, other], hint) == [other]
    assert M.drop_published_elsewhere([copy, other], hint) == [copy, other]


def test_corrections():
    fix = [{"match": "0000-0000-0000-0001:1", "title": "The published title", "date": "2026-10-05", "volume": "41",
            "issue": "2", "pages": "9-20", "url": "https://journal.example/1", "authors": ["Sara Mahmoud", "Ali Omar"]}]
    r = _orcid_work(pub_date=date_parts(2027, 10, 5))
    address = build.slug_for(r)
    assert M.apply_corrections(r, fix)
    r = build.enrich(M.merge_group([r]))
    assert r["citation"] == "Journal X. 2026 Oct 5;41(2):9-20." and r["year"] == 2026
    assert r["title"] == "The published title" and r["read_url"] == "https://journal.example/1"
    assert r["slug"] == address  # links already shared keep working
    assert [(a["name"], a["home"]) for a in r["authors"]] == [("Sara Mahmoud", True), ("Ali Omar", False)]
    assert r["authors"][0]["orcid"] == "0000-0000-0000-0001"
    assert not M.apply_corrections(_orcid_work(orcid_put="0000-0000-0000-0001:2"), fix)


def _paper(title, year, cites, home, cols=("College of Law",), sources=("OpenAlex",), others=(), **kw):
    authors = []
    for name, orcid in home:
        given, _, family = name.rpartition(" ")
        a = person(given, family, [], orcid)
        a["home"] = True
        authors.append(a)
    return {"title": title, "year": year, "cited_by": cites, "authors": [person("X", o) for o in others] + authors,
            "investigators": [], "college_list": list(cols), "sources": list(sources), "open_access": True, **kw}


def test_author_spellings_become_one_person():
    A, B = "0000-0000-0000-000A", "0000-0000-0000-000B"
    recs = [_paper("One", 2024, 1, [("Zainab Al Ghurabli", A)]), _paper("Two", 2024, 1, [("Dr Zainab Al-Ghurabli", "")]),
            _paper("Three", 2024, 1, [("ZAINAB ALGHURABLI", "")]),
            _paper("Four", 2024, 1, [("Omar Saleh", A)]),            # a co-author wrongly given her iD
            _paper("Five", 2024, 1, [("Sara Ali", A[:-1] + "C")]), _paper("Six", 2024, 1, [("Sara Ali", B)]),
            _paper("Seven", 2024, 1, [("زينب الغرابلي", "")])]
    cfg = [{"name": "Zainab Al Ghurabli", "orcid": [A], "also": ["زينب الغرابلي"]}]
    who = build.people_mod.identify(recs, {A: {"given": "Zainab", "family": "Al Ghurabli", "windows": [[2020, 9999]]}}, cfg)
    ids = [r["authors"][0]["pid"] for r in recs]
    assert ids[0] == ids[1] == ids[2] == ids[6] != ids[3]
    assert ids[4] != ids[5]  # same name, two iDs, nothing to show they are one person: kept apart
    assert who[ids[0]]["name"] == "Zainab Al Ghurabli"
    tidy = build.people_mod.tidy
    assert (tidy("Dr/samar Abdulhalim"), tidy("Khan, Faisal"), tidy("Faisal khan, PhD, CPA-Australia"),
            tidy("Fanar SHWEDEH"), tidy("Khaled ALkhaled")) == \
        ("Samar Abdulhalim", "Faisal Khan", "Faisal Khan", "Fanar Shwedeh", "Khaled Alkhaled")


def test_people_list_has_no_clashes():
    seen = {}
    for c in CFG["people"]:
        for x in [" ".join(build.people_mod.tokens(n)) for n in [c["name"]] + (c.get("also") or [])] + (c.get("orcid") or []):
            assert x and seen.setdefault(x, c["name"]) == c["name"], (x, c["name"])


def test_rankings_numbers():
    R = build.rankings
    assert [R.h_index(c) for c in ([], [0, 0], [1], [9, 4, 4, 3, 2], [5, 5, 5, 5, 5])] == [0, 0, 1, 3, 5]
    ali, huda = ("Ali Omar", "0000-0000-0000-0001"), ("Huda Saleh", "0000-0000-0000-0002")
    recs = [_paper("Paper A", 2026, 12, [ali, huda], ("College of Law", "College of Media"), top10=True),
            _paper("Paper B", 2020, 4, [ali], others=("Rossi",)),
            _paper("Paper B!", 2021, 7, [ali]),                       # a second copy: one work, highest count
            _paper("Paper C", 2026, 1, [huda], ("College of Media",), top10=True),  # too few citations yet
            _paper("Paper D", 2025, None, [ali], sources=("ORCID",), open_access=False),
            _paper("RETRACTED: Paper E", 2025, 50, [ali]), _paper("Paper F", 2025, 50, [ali], retracted=True)]
    people = build.people_mod.identify(recs, {}, [])
    who = {p["name"]: i for i, p in people.items()}
    college = R.colleges_of_people(recs, lambda a: set(), {})
    assert college == {who["Ali Omar"]: "College of Law", who["Huda Saleh"]: "College of Media"}
    d = R.compute(recs, people, college, ["College of Law", "College of Media", "College of Dentistry"], 2026)
    a = {x["name"]: x["m"] for x in d["authors"]}
    assert a["Ali Omar"]["all"] == {"papers": 3, "cites": 19, "h": 2, "top10": 1, "cpp": None, "oa": None, "lead": 2}
    assert a["Ali Omar"]["1y"]["papers"] == 1 and a["Huda Saleh"]["all"]["top10"] == 1
    c = {x["name"]: x["m"]["all"] for x in d["colleges"]}
    assert set(c) == {"College of Law", "College of Media"}
    assert (c["College of Law"]["papers"], c["College of Media"]["papers"], c["College of Media"]["authors"]) == (3, 2, 1)
    assert d["totals"]["all"]["papers"] == 4 and d["totals"]["all"]["tracked"] == 3


def test_unique_slugs():
    # Two different works with the same title and no DOI/PMID once crashed the nightly build.
    a = {"title": "Same title", "year": 2024, "journal_display": "Journal A", "authors": [{"short": "Ali A"}]}
    b = {"title": "Same title", "year": 2025, "journal_display": "Journal B", "authors": [{"short": "Saad B"}]}
    c = dict(b)
    seen = set()
    for r in (a, b, c):
        r["slug"] = build.slug_for(r)
        build.unique_slug(r, seen)
    assert a["slug"] == build.slug_for(a)
    assert len({a["slug"], b["slug"], c["slug"]}) == 3
    b2 = dict(b, slug=build.slug_for(b))
    build.unique_slug(b2, {a["slug"]})
    assert b2["slug"] == b["slug"]  # same address on the next night


def test_cover_theme_follows_college_then_discipline():
    th = lambda cols, discs=(): build.cover_theme({"college_list": list(cols), "discipline_list": list(discs)}, CFG)  # noqa: E731,E501
    assert th(["College of Dentistry"]) == ("dentistry", "College of Dentistry")
    assert th(["College of Business", "College of Law"]) == ("business", "College of Business")
    assert th(["College not stated"], ["Computing & AI"]) == ("technology", "Computing & AI")
    assert th(["College not stated"]) == ("network", "")
    # every college and discipline has a theme with a colour and a drawing
    themes = CFG["site"]["cover_themes"]
    for c in CFG["colleges"] + CFG["disciplines"]:
        assert c.get("cover") in themes and c["cover"] in build.covers.MOTIFS, c["name"]


def test_cover_text_has_no_missing_glyphs():
    assert build.cover_text("Precision\u2010Driven Multi\u2011Cropping") == "Precision-Driven Multi-Cropping"
    assert build.cover_text("plain title") == "plain title"


def test_cover_images(tmp=Path("/tmp")):
    from PIL import Image
    for title, lang in (("Aβ42 and GSK-3β: a dual-target study", "en"), ("دور التمكين النفسي في تحقيق", "ar")):
        for col in [c["name"] for c in CFG["colleges"]] + ["College not stated"]:
            rec = {"title": title, "journal_display": "Journal", "type_label": "Journal article", "year": 2026,
                   "slug": title[:5], "is_rtl": lang == "ar", "college_list": [col], "discipline_list": []}
            out = tmp / f"cover_{lang}.jpg"
            build.make_cover(rec, CFG, out)
            assert Image.open(out).size == (1200, 630)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)

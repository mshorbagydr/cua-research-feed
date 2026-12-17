"""PubMed (NCBI E-utilities): affiliation search, full records in XML."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from common import (INLINE_TAGS, Http, date_parts, html, log, new_record, person)

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


def inline_html(el: ET.Element | None) -> str:
    """Element text as safe HTML, keeping only italics/bold/sup/sub."""
    if el is None:
        return ""
    out = [html.escape(el.text or "", quote=False)]
    for child in el:
        inner = inline_html(child)
        tag = child.tag.lower()
        if tag in INLINE_TAGS:
            tag = {"em": "i", "strong": "b"}.get(tag, tag)
            out.append(f"<{tag}>{inner}</{tag}>")
        else:
            out.append(inner)
        out.append(html.escape(child.tail or "", quote=False))
    return re.sub(r"\s+", " ", "".join(out)).strip()


def plain(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def parse_date(el: ET.Element | None) -> dict | None:
    if el is None:
        return None
    year, month, day = plain(el.find("Year")), plain(el.find("Month")), plain(el.find("Day"))
    if not year:
        m = re.match(r"(\d{4})\s*([A-Za-z]{3})?", plain(el.find("MedlineDate")))  # "2026 Nov-Dec"
        if not m:
            return None
        year, month = m.group(1), m.group(2) or ""
    return date_parts(year, month, day)


def parse_person(el: ET.Element) -> dict:
    affs = [plain(a) for a in el.findall("AffiliationInfo/Affiliation")]
    orcid = ""
    for ident in el.findall("Identifier"):
        if ident.get("Source", "").upper() == "ORCID":
            orcid = plain(ident)
    return person(plain(el.find("ForeName")), plain(el.find("LastName")), affs, orcid,
                  collective=plain(el.find("CollectiveName")))


def parse_article(pa: ET.Element) -> dict:
    mc = pa.find("MedlineCitation")
    art = mc.find("Article")
    journal = art.find("Journal")
    issue = journal.find("JournalIssue")
    rec = new_record("PubMed")
    rec["pmid"] = plain(mc.find("PMID"))
    rec["title_html"] = inline_html(art.find("ArticleTitle")) or inline_html(art.find("VernacularTitle"))
    rec["title"] = plain(art.find("ArticleTitle")) or plain(art.find("VernacularTitle"))
    rec["abstract"] = [{"label": (at.get("Label") or "").strip().title(), "html": inline_html(at), "text": plain(at)}
                       for at in art.findall("Abstract/AbstractText")]
    ids = {a.get("IdType"): plain(a) for a in pa.findall("PubmedData/ArticleIdList/ArticleId")}
    rec["doi"] = ids.get("doi", "") or next((plain(e) for e in art.findall("ELocationID")
                                             if e.get("EIdType") == "doi"), "")
    rec["pmcid"] = ids.get("pmc", "")
    pages = plain(art.find("Pagination/MedlinePgn"))
    if not pages:
        sp, ep = plain(art.find("Pagination/StartPage")), plain(art.find("Pagination/EndPage"))
        pages = f"{sp}-{ep}" if sp and ep else sp
    rec["pages"] = pages
    for h in pa.findall("PubmedData/History/PubMedPubDate"):
        if h.get("PubStatus") in ("entrez", "pubmed") and rec["entrez_date"] is None:
            rec["entrez_date"] = parse_date(h)
    for ad in art.findall("ArticleDate"):
        if ad.get("DateType", "Electronic") == "Electronic":
            rec["epub_date"] = parse_date(ad)
    rec["authors"] = [parse_person(a) for a in art.findall("AuthorList/Author")]
    rec["investigators"] = [parse_person(a) for a in mc.findall("InvestigatorList/Investigator")]
    rec["journal"] = plain(journal.find("Title"))
    rec["journal_abbr"] = plain(journal.find("ISOAbbreviation")) or plain(mc.find("MedlineJournalInfo/MedlineTA"))
    rec["issn"] = plain(journal.find("ISSN"))
    if issue is not None:
        rec["volume"], rec["issue"] = plain(issue.find("Volume")), plain(issue.find("Issue"))
        rec["pub_date"] = parse_date(issue.find("PubDate"))
    rec["status"] = plain(pa.find("PubmedData/PublicationStatus"))
    rec["pub_types"] = [plain(p) for p in art.findall("PublicationTypeList/PublicationType")]
    low = " ".join(rec["pub_types"]).lower()
    if "erratum" in low or "retraction of publication" in low:
        rec["type"] = "skip"
    elif "review" in low:
        rec["type"] = "review"
    elif any(t in low for t in ("editorial", "letter", "comment")) and "journal article" not in low:
        rec["type"] = "editorial"
    else:
        rec["type"] = "article"
    rec["keywords"] = [plain(k) for k in mc.findall("KeywordList/Keyword") if plain(k)]
    rec["mesh"] = [plain(m.find("DescriptorName")) for m in mc.findall("MeshHeadingList/MeshHeading")]
    rec["language"] = plain(art.find("Language"))
    rec["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{rec['pmid']}/"
    return rec


def eutils(http: Http, endpoint: str, params: dict, api_key: str | None, post: bool = False):
    params = {**params, "tool": "university-research-feed", "email": http.email}
    if api_key:
        params["api_key"] = api_key
    url = f"{EUTILS}/{endpoint}"
    return http.post(url, params) if post else http.get(url, params)


def search(http: Http, query: str, api_key: str | None) -> list[str]:
    r = eutils(http, "esearch.fcgi", {"db": "pubmed", "term": query, "retmax": 9999,
                                      "retmode": "json", "sort": "pub_date"}, api_key)
    res = r.json()["esearchresult"]
    log(f"PubMed: {res['count']} records match the search")
    return res["idlist"]


def fetch(http: Http, pmids: list[str], api_key: str | None) -> list[dict]:
    out = []
    for i in range(0, len(pmids), 150):
        batch = pmids[i:i + 150]
        r = eutils(http, "efetch.fcgi", {"db": "pubmed", "id": ",".join(batch), "retmode": "xml"}, api_key, post=True)
        out += [parse_article(e) for e in ET.fromstring(r.content).findall("PubmedArticle")]
    return out

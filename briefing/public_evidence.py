"""Collect dated, condition-matched public references without making care claims."""

import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from html.parser import HTMLParser
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import UUID
from xml.etree import ElementTree

import httpx

from briefing.conditions import ConditionProfile, condition_words
from briefing.contracts import CollectedPack, Evidence, EvidenceField, PackProvider, SourceCoverage, SourceResult
from briefing.source_http import get_source

MEDLINEPLUS = "https://wsearch.nlm.nih.gov/ws/query"
PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
FDA = "https://api.fda.gov/drug/label.json"
TIMEOUT = 5
LITERATURE_TYPES = ("Practice Guideline", "Guideline", "Systematic Review")
PUBMED_INTERVAL = 0.35
_pubmed_lock = Lock()
_next_pubmed_request = 0.0


def contains_condition(text: str, term: str) -> bool:
    return f" {condition_words(term)} " in f" {condition_words(text)} "


def compact_text(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


class TopicSections(HTMLParser):
    def __init__(self, markup: str):
        super().__init__()
        self.blocks: list[tuple[str, str]] = []
        self.tag = None
        self.parts: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        if tag in {"h2", "h3", "h4", "p", "li"} and self.tag is None:
            self.tag = tag
            self.parts = []

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.blocks.append((tag, " ".join("".join(self.parts).split())))
            self.tag = None

    def handle_data(self, data):
        if self.tag is not None:
            self.parts.append(data)


def topic_fields(topic: ElementTree.Element) -> list[EvidenceField]:
    summary = topic.find("full-summary")
    markup = summary.text if summary is not None and not len(summary) else (
        ElementTree.tostring(summary, encoding="unicode") if summary is not None else ""
    )
    blocks = TopicSections(markup or "").blocks
    overview = next((text for tag, text in blocks if tag == "p" and text), topic.get("meta-desc", ""))
    fields = [EvidenceField(label="Topic excerpt", value=compact_text(overview, 340))] if overview else []
    care_heading = next((
        index for index, (tag, text) in enumerate(blocks)
        if tag.startswith("h") and re.search(r"\b(treat(?:ment|ments|ed)?|manag(?:e|ement))\b", text, re.I)
    ), None)
    if care_heading is not None:
        care = []
        for tag, text in blocks[care_heading + 1:]:
            if tag.startswith("h"):
                break
            care.append(("• " if tag == "li" else "") + text)
        if care:
            fields.append(EvidenceField(label="Treatment section excerpt", value=compact_text(" ".join(care), 700)))
    return fields


def selected_topic(response: httpx.Response, term: str, retrieved: datetime) -> list[Evidence]:
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError as error:
        raise ValueError("Invalid MedlinePlus response") from error
    if root.tag != "nlmSearchResult" or root.findtext("count") is None:
        raise ValueError("Invalid MedlinePlus result")
    for topic in root.findall("./list/document/content/health-topic"):
        title = topic.attrib["title"]
        names = [title, *(element.text or "" for element in topic.findall("also-called"))]
        if condition_words(term) not in {condition_words(name) for name in names}:
            continue
        url = urlsplit(topic.attrib["url"])
        if url.scheme != "https" or url.netloc != "medlineplus.gov":
            continue
        return [Evidence(
            id=f"medlineplus-{topic.attrib['id']}", kind="Health topic evidence", title=title,
            publisher="MedlinePlus · U.S. National Library of Medicine", location="Health topic summary",
            sourceDate="Page revision date not supplied", retrievedAt=retrieved, url=url.geturl(),
            fields=topic_fields(topic),
        )]
    return []


def evidence_result(records: list[Evidence]) -> SourceResult:
    return SourceResult(values={"retainedRecordCount": len(records)}, citationIds=[record.id for record in records])


def health_topics(term: str, retrieved: datetime) -> list[Evidence]:
    return get_source(
        "medlineplus.health_topics", MEDLINEPLUS, lambda response: selected_topic(response, term, retrieved),
        params={"db": "healthTopics", "term": f'"{term}"', "rettype": "topic", "retmax": 8, "tool": "scopeleaf"},
        inspect=evidence_result, timeout_seconds=TIMEOUT, summarize=lambda results: {"record_count": len(results)},
    )


def pubmed_ids(response: httpx.Response) -> list[str]:
    result = response.json()["esearchresult"]
    matches = result["idlist"]
    if not isinstance(matches, list) or any(not re.fullmatch(r"\d+", item) for item in matches):
        raise ValueError("Invalid PubMed ID list")
    return matches[:12]


def literature_records(response: httpx.Response, term: str, retrieved: datetime) -> list[Evidence]:
    result = response.json()["result"]
    records = []
    for uid in result["uids"]:
        entry = result[uid]
        title = entry["title"]
        category = next((value for value in LITERATURE_TYPES if value in entry.get("pubtype", [])), None)
        if not category or not re.fullmatch(r"\d+", uid) or not contains_condition(title, term):
            continue
        records.append((LITERATURE_TYPES.index(category), Evidence(
            id=f"pubmed-{uid}", kind="Literature evidence", title=title,
            publisher=entry.get("fulljournalname") or "PubMed", location=f"PubMed · PMID {uid}",
            sourceDate=entry.get("pubdate") or "Publication date not supplied", retrievedAt=retrieved,
            url=f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
            fields=[EvidenceField(label="Indexed publication type", value=category)],
        )))
    return [record for _, record in sorted(records, key=lambda entry: entry[0])[:4]]


def get_pubmed(endpoint: str, *, params: dict, timeout: int) -> httpx.Response:
    global _next_pubmed_request
    with _pubmed_lock:
        delay = _next_pubmed_request - monotonic()
        if delay > 0:
            sleep(delay)
        _next_pubmed_request = monotonic() + PUBMED_INTERVAL
    return httpx.get(endpoint, params=params, timeout=timeout)


def practice_literature(term: str, retrieved: datetime) -> list[Evidence]:
    params = {"db": "pubmed", "retmode": "json", "tool": "scopeleaf"}
    types = " OR ".join(f"{value}[Publication Type]" for value in LITERATURE_TYPES)
    ids = get_source(
        "pubmed.search", f"{PUBMED}/esearch.fcgi", pubmed_ids, get=get_pubmed,
        params={**params, "term": f'"{term}"[Title] AND ({types})', "retmax": 12, "sort": "relevance"},
        inspect=lambda records: SourceResult(values={"recordCount": len(records), "pmids": records}),
        timeout_seconds=TIMEOUT, summarize=lambda results: {"record_count": len(results)},
    )
    if not ids:
        return []
    return get_source(
        "pubmed.summaries", f"{PUBMED}/esummary.fcgi", lambda response: literature_records(response, term, retrieved),
        get=get_pubmed, params={**params, "id": ",".join(ids)}, inspect=evidence_result,
        timeout_seconds=TIMEOUT, summarize=lambda results: {"record_count": len(results)},
    )


def label_records(response: httpx.Response, term: str, retrieved: datetime) -> list[Evidence]:
    payload = response.json()
    if response.status_code == 404 and payload.get("error", {}).get("code") == "NOT_FOUND":
        return []
    response.raise_for_status()
    records: dict[str, Evidence] = {}
    for entry in payload["results"]:
        indications = " ".join(entry.get("indications_and_usage", []))
        passage = next((
            sentence for sentence in re.split(r"(?<=[.!?])\s+", indications)
            if contains_condition(sentence, term) and re.search(r"\bindicated\b", sentence, re.I)
            and not re.search(r"\bnot indicated\b", sentence, re.I)
        ), None)
        if passage is None:
            continue
        fda = entry.get("openfda", {})
        names = fda.get("brand_name") or fda.get("generic_name") or []
        applications = [item for item in fda.get("application_number", []) if re.fullmatch(r"(?:NDA|ANDA|BLA)\d+", item)]
        if not names or not applications or not entry.get("set_id"):
            continue
        key = applications[0]
        set_id = UUID(entry["set_id"])
        label_date = entry.get("effective_time")
        effective = datetime.strptime(label_date, "%Y%m%d").date().isoformat() if label_date else "Date not supplied"
        records.setdefault(key, Evidence(
            id=f"label-{set_id}", kind="Drug label reference", title=names[0],
            publisher="U.S. Food and Drug Administration · openFDA", location="Indications and Usage",
            sourceDate=effective, retrievedAt=retrieved,
            url=f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_id}",
            fields=[
                EvidenceField(label="Application listed on label", value=key),
                EvidenceField(label="Indications and usage excerpt", value=compact_text(passage, 700)),
            ],
        ))
        if len(records) == 3:
            break
    return list(records.values())


def drug_labels(term: str, retrieved: datetime) -> list[Evidence]:
    first, _, remainder = term.partition(" ")
    phrases = [f'"{term}"']
    if remainder and first.isalpha() and len(first) >= 5:
        phrases.append(f'''"{first}'s {remainder}"''')
    elif remainder and first.lower().endswith("'s") and first[:-2].isalpha():
        phrases.append(f'"{first[:-2]} {remainder}"')
    # Label text can use a possessive eponym where a terminology source does
    # not. The normalized condition must still match the actual indication.
    query = " OR ".join(phrases)
    return get_source(
        "openfda.drug_labels", FDA, lambda response: label_records(response, term, retrieved),
        params={"search": f"indications_and_usage:({query})", "sort": "effective_time:desc", "limit": 10},
        inspect=evidence_result, timeout_seconds=TIMEOUT, accepted_statuses=(404,),
        summarize=lambda results: {"record_count": len(results)},
    )


def collect_public_evidence(profile: ConditionProfile) -> tuple[CollectedPack, list[Evidence]]:
    term = profile.scope.condition
    if not profile.is_lookup:
        term = profile.registry_query if '"' not in profile.registry_query else term.partition(" (")[0]
    retrieved = datetime.now(timezone.utc)
    sources: dict[PackProvider, SourceCoverage] = {}
    evidence: list[Evidence] = []
    with ThreadPoolExecutor(max_workers=3) as executor:
        pending = {
            provider: executor.submit(copy_context().run, fetch, term, retrieved)
            for provider, fetch in (
                ("healthTopics", health_topics), ("practiceLiterature", practice_literature), ("drugLabels", drug_labels),
            )
        }
        for provider, future in pending.items():
            try:
                records = future.result()
            except (httpx.HTTPError, httpx.InvalidURL, ValueError):
                sources[provider] = SourceCoverage(status="failed", citationIds=[])
            else:
                evidence.extend(records)
                sources[provider] = SourceCoverage(
                    status="available" if records else "empty", citationIds=[record.id for record in records],
                )
    return CollectedPack(collectedAt=datetime.now(timezone.utc), sources=sources), evidence

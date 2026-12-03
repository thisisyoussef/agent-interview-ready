"""Reviewed population-level summaries and a pinned FDA approval example."""

import hashlib
import json
import math
import os
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

import httpx
from qdrant_client import QdrantClient, models

from briefing.contracts import ASTHMA_SCOPE, CareClaim, ConditionScope, Evidence, EvidenceField
from briefing.pilot_evidence import PILOT_GUIDELINES, pilot_approval
from briefing.telemetry import span
from briefing.source_http import EmptySourceResponse, call_source

GUIDE = (
    "https://www.nhlbi.nih.gov/sites/default/files/publications/"
    "Asthma%20Clinicians%20Guide%20508_02-03-21.pdf"
)
FDA_URL = "https://www.fda.gov/drugs/drug-trials-snapshots/drug-trials-snapshots-exdensur"
REVIEWED_AT = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)

GUIDELINE_ENTRIES = [
    (
        "nhlbi-2020-steps-3-4", 4, "Steps 3–4 · persistent asthma",
        "People aged 12 and older with moderate to severe persistent asthma already taking low- or medium-dose inhaled corticosteroids. This brief covers the adults in that group.",
        "For moderate to severe persistent asthma, the NHLBI guide favors one inhaled corticosteroid–formoterol inhaler for both maintenance and symptom relief at steps 3–4.",
    ),
    (
        "nhlbi-2020-step-2", 4, "Step 2 · mild persistent asthma",
        "People aged 12 and older with mild persistent asthma. This brief covers the adults in that group.",
        "For mild persistent asthma, the guide describes daily inhaled corticosteroids with a separate reliever, or using an inhaled corticosteroid and a short-acting reliever together as needed.",
    ),
    (
        "nhlbi-2020-lama", 5, "Long-acting muscarinic antagonists",
        "People aged 12 and older with uncontrolled persistent asthma on a combination inhaled corticosteroid and long-acting beta agonist. This brief covers the adults in that group.",
        "For persistent asthma that remains uncontrolled on combination controller treatment, the guide describes adding a long-acting muscarinic antagonist as a conditional option.",
    ),
]


def guideline_pack(condition_id: str = "asthma") -> list[Evidence]:
    if condition_id != "asthma":
        return list(PILOT_GUIDELINES.get(condition_id, ()))
    return [
        Evidence(
            id=source_id, kind="Guideline evidence",
            title="2020 Focused Updates to the Asthma Management Guidelines",
            publisher="National Heart, Lung, and Blood Institute",
            location=f"Clinician’s Guide, p. {page} · {section}",
            sourceDate="December 2020 edition", retrievedAt=REVIEWED_AT,
            url=f"{GUIDE}#page={page}",
            fields=[
                EvidenceField(label="Applicable population", value=population),
                EvidenceField(label="Reviewed summary", value=summary),
            ],
        )
        for source_id, page, section, population, summary in GUIDELINE_ENTRIES
    ]


def approval_evidence(condition_id: str = "asthma") -> tuple[CareClaim, Evidence] | None:
    if condition_id != "asthma":
        return pilot_approval(condition_id)
    text = (
        "The FDA approved Exdensur (depemokimab-ulaa) as add-on maintenance "
        "treatment for severe asthma with an eosinophilic phenotype in people "
        "aged 12 and older, including adults."
    )
    source = Evidence(
        id="fda-bla761458-asthma", kind="FDA evidence", title="Exdensur (depemokimab-ulaa)",
        publisher="U.S. Food and Drug Administration",
        location="Drug Trials Snapshot · BLA 761458",
        sourceDate="Approved December 16, 2025", retrievedAt=REVIEWED_AT, url=FDA_URL,
        fields=[
            EvidenceField(label="Jurisdiction", value="United States"),
            EvidenceField(label="FDA indication summary", value=text),
        ],
    )
    return CareClaim(text=text, citationId=source.id), source


def ollama_url() -> str:
    return os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


def ollama_thread_options() -> dict[str, int]:
    threads = os.getenv("BRIEFING_OLLAMA_THREADS")
    return {"num_thread": int(threads)} if threads else {}


class EmbeddingFailed(RuntimeError):
    pass


class GuidelineIndex:
    def __init__(self, client: QdrantClient, scope: ConditionScope = ASTHMA_SCOPE):
        self.client = client
        self.model = os.getenv("BRIEFING_EMBEDDING_MODEL", "nomic-embed-text")
        self.scope = scope
        self.pack = guideline_pack(scope.conditionId)
        prefix = "adult_asthma_" if scope == ASTHMA_SCOPE else f"{scope.conditionId}_"
        self.embedding_limits = {"num_batch": 256, "num_ctx": 1024} if ollama_thread_options() else {}
        contents = [self.model, [entry.model_dump(mode="json") for entry in self.pack]]
        if self.embedding_limits:
            contents.append(self.embedding_limits)
        fingerprint = json.dumps(contents)
        self.collection = prefix + hashlib.sha256(fingerprint.encode()).hexdigest()[:16]

    def embed(self, texts: list[str], *, purpose: str) -> list[list[float]]:
        def decode(response: httpx.Response) -> list[list[float]]:
            vectors = response.json()["embeddings"]
            if vectors == [] or vectors == [[] for _ in texts]:
                raise EmptySourceResponse("Ollama returned no embedding vectors")
            if (
                not isinstance(vectors, list) or len(vectors) != len(texts)
                or any(
                    not isinstance(vector, list) or not vector or len(vector) != len(vectors[0])
                    or any(type(value) not in (int, float) or not math.isfinite(value) for value in vector)
                    for vector in vectors
                )
            ):
                raise ValueError("Invalid embedding response")
            return vectors

        timeout = 20
        body = {"model": self.model, "input": texts}
        if self.embedding_limits:
            body["options"] = {**ollama_thread_options(), **self.embedding_limits}
        return call_source(
            "ollama.embed",
            lambda: httpx.post(
                f"{ollama_url()}/api/embed", json=body, timeout=timeout,
            ),
            decode,
            timeout_seconds=timeout,
            inputs={"model": self.model, "purpose": purpose, "text_count": len(texts)},
            summarize=lambda vectors: {
                "vector_count": len(vectors), "dimensions": len(vectors[0]) if vectors else 0,
            },
        )

    def ingest(self) -> str:
        if self.client.collection_exists(self.collection):
            if self.client.count(self.collection, exact=True).count == len(self.pack):
                return "reused"
            self.client.delete_collection(self.collection)
        vectors = self.embed([
            f"search_document: {self.scope.condition}. " + " ".join(field.value for field in entry.fields)
            for entry in self.pack
        ], purpose="ingestion")
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
        )
        self.client.upsert(
            self.collection,
            points=[
                models.PointStruct(id=str(uuid5(NAMESPACE_URL, entry.id)), vector=vector,
                                   payload=entry.model_dump(mode="json"))
                for entry, vector in zip(self.pack, vectors, strict=True)
            ],
        )

        return "installed"

    def retrieve(self) -> list[Evidence]:
        query = (
            "Adult asthma maintenance and symptom relief, persistent asthma care"
            if self.scope == ASTHMA_SCOPE else f"{self.scope.condition} adult management and standard of care"
        )
        try:
            vector, = self.embed([f"search_query: {query}"], purpose="retrieval")
        except EmptySourceResponse:
            raise
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
            raise EmbeddingFailed("Could not embed the guideline query") from error
        with span("qdrant.search", run_type="retriever", inputs={
            "collection": self.collection, "limit": len(self.pack),
        }) as output:
            try:
                response = self.client.query_points(
                    self.collection, query=vector, limit=len(self.pack), with_payload=True,
                )
            except Exception:
                output.update(status="failed", error_code="index_query_failed")
                raise
            reviewed = {entry.id: entry for entry in self.pack}
            entries = [
                reviewed[source_id]
                for point in response.points
                if isinstance(point.payload, dict)
                and isinstance(source_id := point.payload.get("id"), str)
                and source_id in reviewed
            ]
            output.update(
                status="ok", returned_point_count=len(response.points),
                reviewed_match_count=len(entries),
            )
            return entries

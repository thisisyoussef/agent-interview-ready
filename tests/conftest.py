from datetime import datetime, timezone

import pytest

from briefing.contracts import CollectedPack, SourceCoverage


@pytest.fixture
def empty_public_sources():
    def collect(_profile):
        return CollectedPack(collectedAt=datetime.now(timezone.utc), sources={
            provider: SourceCoverage(status="empty", citationIds=[])
            for provider in ("healthTopics", "practiceLiterature", "drugLabels")
        }), []

    return collect

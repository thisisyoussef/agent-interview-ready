import argparse
import logging
import time

from dotenv import load_dotenv
from qdrant_client import QdrantClient

from briefing.conditions import PROFILES, hosted_scope
from briefing.evidence import GuidelineIndex
from briefing.queue import RunQueue, state_dir
from briefing.telemetry import trace_client, trace_execution
from briefing.workflow import Checkpoint, build_workflow, invoke_workflow

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Install the guideline pack or serve the durable queue")
    parser.add_argument("--ingest-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    load_dotenv()
    langsmith = trace_client()
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    index_client = QdrantClient(path=str(directory / "qdrant"))
    try:
        allowed = hosted_scope()
        indexes = {
            condition_id: GuidelineIndex(index_client, profile.scope)
            for condition_id, profile in PROFILES.items()
            if profile.scope.evidencePackVersion and (allowed is None or profile.scope == allowed)
        }
        for condition_id, index in indexes.items():
            try:
                with trace_execution("briefing.ingest_guidelines", langsmith) as output:
                    index.ingest()
                    output.update(status="ok", guideline_count=len(index.pack))
                logger.info("Guideline pack installed: %s", index.collection)
            except Exception as error:
                if args.ingest_only:
                    raise
                logger.warning("Guideline pack setup unavailable for %s (%s)", condition_id, type(error).__name__)
        if args.ingest_only:
            return
        queue = RunQueue(directory / "runs.sqlite")
        logger.info("Briefing worker ready")
        while True:
            claim = queue.claim()
            if claim is None:
                time.sleep(0.4)
                continue
            try:
                profile = PROFILES[claim.scope.conditionId]
                if allowed is not None and claim.scope != allowed:
                    raise ValueError("Queued scope is outside the public demo")
                if claim.scope != profile.scope:
                    raise ValueError("Queued scope uses a condition policy or evidence pack that is no longer installed")
                graph = build_workflow(
                    indexes.get(profile.scope.conditionId), lambda: queue.latest_live_registry(claim.scope),
                    lambda value: queue.save_checkpoint(claim, value), claim.county_fips, profile,
                    record_stage=lambda stage: queue.record_stage(claim, stage),
                )
                checkpoint = Checkpoint.model_validate_json(claim.checkpoint) if claim.checkpoint else None
                brief = invoke_workflow(graph, checkpoint, langsmith)
                if queue.finish(claim, brief):
                    logger.info("Completed run %s (%s, %s studies)", claim.id, brief.registry, len(brief.trials))
            except Exception as error:
                logger.error("Run %s failed (%s)", claim.id, type(error).__name__)
                queue.finish(claim, None)
    finally:
        index_client.close()
        if langsmith is not None:
            langsmith.flush(timeout=5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

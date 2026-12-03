import argparse
import logging
import time

from dotenv import load_dotenv
from langsmith import Client
from qdrant_client import QdrantClient

from briefing.conditions import PROFILES, profile_for_scope, scope_visible
from briefing.contracts import Brief
from briefing.evidence import GuidelineIndex
from briefing.public_evidence import collect_public_evidence
from briefing.queue import Claim, RunQueue, state_dir
from briefing.telemetry import LeaseExpired, active_trace_id, span, trace_client, trace_execution
from briefing.workflow import Checkpoint, build_workflow, invoke_workflow

logger = logging.getLogger(__name__)


def publish_run(queue: RunQueue, claim: Claim, brief: Brief | None) -> bool:
    with span("publish_run", inputs={"target_status": "completed" if brief is not None else "failed"}) as output:
        try:
            persisted = queue.finish(claim, brief)
        except Exception:
            output.update(status="failed", error_code="publication_failed")
            raise
        output.update(status="ok" if persisted else "failed", persisted=persisted)
        if not persisted:
            output["error_code"] = "lease_expired"
        return persisted


def execute_claim(queue: RunQueue, claim: Claim, indexes: dict[str, GuidelineIndex], langsmith: Client | None) -> None:
    profile = profile_for_scope(claim.scope) if scope_visible(claim.scope) else None
    with trace_execution("briefing.worker_run", langsmith, inputs={
        "trace_schema_version": 2,
        "condition_id": profile.scope.conditionId if profile and not profile.is_lookup else None,
        "registry_policy_version": profile.scope.registryPolicyVersion if profile else None,
        "evidence_pack_version": profile.scope.evidencePackVersion if profile else None,
        "county_requested": claim.county_fips is not None,
        "lease_attempt": claim.attempt, "job_age_seconds": round(claim.age_seconds, 3),
        "checkpoint_present": claim.checkpoint is not None,
    }) as output:
        if trace_id := active_trace_id():
            logger.info("Started run %s (LangSmith trace %s)", claim.id, trace_id)
        brief = None
        failure_code = None
        try:
            if profile is None:
                failure_code = "scope_unavailable"
                raise ValueError("Queued scope uses a condition policy or evidence pack that is no longer installed")
            checkpoint = None
            if claim.checkpoint is not None:
                with span("load_checkpoint", inputs={"lease_attempt": claim.attempt}) as loaded:
                    try:
                        checkpoint = Checkpoint.model_validate_json(claim.checkpoint)
                    except ValueError:
                        loaded.update(status="failed", error_code="invalid_checkpoint")
                        failure_code = "invalid_checkpoint"
                        raise
                    loaded.update(status="ok", restored=True)
            graph = build_workflow(
                indexes.get(profile.scope.conditionId) if profile.scope.evidencePackVersion else None,
                lambda: queue.latest_live_registry(claim.scope),
                lambda value: queue.save_checkpoint(claim, value), claim.county_fips, profile,
                collect_public=collect_public_evidence,
                record_stage=lambda stage: queue.record_stage(claim, stage),
            )
            brief = invoke_workflow(graph, checkpoint)
        except Exception as error:
            failure_code = failure_code or ("lease_expired" if isinstance(error, LeaseExpired) else "workflow_failed")
            logger.error("Run %s failed (%s)", claim.id, type(error).__name__)

        try:
            persisted = publish_run(queue, claim, brief)
        except Exception:
            output.update(status="failed", error_code="publication_failed", publication_status="write_failed")
            if brief is None:
                raise
            logger.error("Run %s could not publish the completed brief", claim.id)
            output["publication_status"] = "failed" if publish_run(queue, claim, None) else "lease_lost"
            return

        if not persisted:
            logger.warning("Run %s could not be published because its lease expired", claim.id)
            output.update(status="failed", error_code="lease_expired", publication_status="lease_lost")
            return

        output["publication_status"] = "completed" if brief is not None else "failed"
        if brief is not None:
            output.update(status="ok", registry_status=brief.registry, burden_status=brief.burden.status)
            logger.info("Completed run %s (%s, %s studies)", claim.id, brief.registry, len(brief.trials))
        else:
            output.update(status="failed", error_code=failure_code)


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
        indexes = {
            condition_id: GuidelineIndex(index_client, profile.scope)
            for condition_id, profile in PROFILES.items()
            if profile.scope.evidencePackVersion and scope_visible(profile.scope)
        }
        for condition_id, index in indexes.items():
            try:
                with trace_execution("briefing.ingest_guidelines", langsmith, inputs={
                    "condition_id": condition_id, "collection": index.collection, "pack_count": len(index.pack),
                }) as output:
                    mode = index.ingest()
                    output.update(status="ok", index_mode=mode, guideline_count=len(index.pack))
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
            execute_claim(queue, claim, indexes, langsmith)
    finally:
        index_client.close()
        if langsmith is not None:
            langsmith.flush(timeout=5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

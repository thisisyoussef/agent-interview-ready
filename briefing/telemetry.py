"""LangSmith spans containing only explicitly selected operational fields."""

import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from langsmith import Client, RunTree, tracing_context

logger = logging.getLogger(__name__)
_current_span: ContextVar[RunTree | None] = ContextVar("briefing_span", default=None)


class LeaseExpired(RuntimeError):
    """The queue refused a write from an expired worker claim."""


def trace_client() -> Client | None:
    if os.getenv("LANGSMITH_TRACING", "").lower() != "true" or not os.getenv("LANGSMITH_API_KEY"):
        return None
    try:
        return Client(hide_metadata=True, omit_traced_runtime_info=True,
                      timeout_ms=3000, tracing_mode="langsmith")
    except Exception:
        logger.warning("Could not initialize briefing tracing")
        return None


def active_trace_id() -> UUID | None:
    run = _current_span.get()
    return run.trace_id if run is not None else None


@contextmanager
def span(name: str, *, inputs: dict | None = None, run_type: str = "chain",
         client: Client | None = None):
    """Yield a summary to populate. Never serialize state or exceptions."""
    output = {}
    parent = _current_span.get()
    if parent is None and client is None:
        yield output
        return

    try:
        run = (
            parent.create_child(name=name, run_type=run_type, inputs=inputs or {})
            if parent else RunTree(
                name=name, run_type=run_type, inputs=inputs or {}, ls_client=client,
                project_name=os.getenv("LANGSMITH_PROJECT") or "agent-interview",
            )
        )
        run.post()
    except Exception:
        logger.warning("Could not start briefing trace span")
        yield output
        return

    token = _current_span.set(run)
    try:
        yield output
    except BaseException as error:
        output.setdefault("status", "failed")
        output.setdefault("error_code", "lease_expired" if isinstance(error, LeaseExpired) else "stage_failed")
        raise
    finally:
        _current_span.reset(token)
        try:
            run.end(outputs=output, error=output.get("error_code") if output.get("status") == "failed" else None)
            run.patch()
        except Exception:
            logger.warning("Could not finish briefing trace span")


@contextmanager
def trace_execution(name: str, client: Client | None, *, inputs: dict):
    # Native LangGraph callbacks would capture graph state, payloads and exception text.
    with tracing_context(enabled=False, parent=False):
        with span(name, client=client, inputs=inputs) as output:
            yield output

"""LangSmith spans containing only explicitly selected operational fields."""

import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar

from langsmith import Client, RunTree, tracing_context

logger = logging.getLogger(__name__)
_current_span: ContextVar[RunTree | None] = ContextVar("briefing_span", default=None)


def trace_client() -> Client | None:
    if os.getenv("LANGSMITH_TRACING", "").lower() != "true" or not os.getenv("LANGSMITH_API_KEY"):
        return None
    try:
        return Client(hide_inputs=True, hide_metadata=True, omit_traced_runtime_info=True,
                      timeout_ms=3000, tracing_mode="langsmith")
    except Exception:
        logger.warning("Could not initialize briefing tracing")
        return None


@contextmanager
def span(name: str, *, run_type: str = "chain", client: Client | None = None):
    """Yield a summary to populate. Never serialize state or exceptions."""
    output = {}
    parent = _current_span.get()
    if parent is None and client is None:
        yield output
        return

    try:
        run = (
            parent.create_child(name=name, run_type=run_type, inputs={})
            if parent else RunTree(
                name=name, run_type=run_type, inputs={}, ls_client=client,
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
    except BaseException:
        output.setdefault("status", "failed")
        output.setdefault("error_code", "stage_failed")
        raise
    finally:
        _current_span.reset(token)
        try:
            run.end(outputs=output, error=output.get("error_code") if output.get("status") == "failed" else None)
            run.patch()
        except Exception:
            logger.warning("Could not finish briefing trace span")


@contextmanager
def trace_execution(name: str, client: Client | None):
    # Native LangGraph callbacks would capture graph state, payloads and exception text.
    with tracing_context(enabled=False, parent=False):
        with span(name, client=client) as output:
            yield output

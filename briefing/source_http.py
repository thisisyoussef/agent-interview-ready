"""Bounded calls for read-only source operations, with safe per-attempt diagnostics."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from time import sleep
from typing import TypeVar

import httpx

from briefing.contracts import SourceCall, SourceRequest, SourceResult
from briefing.telemetry import span

T = TypeVar("T")
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 0.25

_source_calls: ContextVar[list[SourceCall] | None] = ContextVar("source_calls", default=None)


@contextmanager
def capture_source_calls() -> Iterator[list[SourceCall]]:
    calls: list[SourceCall] = []
    token = _source_calls.set(calls)
    try:
        yield calls
    finally:
        _source_calls.reset(token)


class EmptySourceResponse(ValueError):
    """A valid response omitted the output required by the operation."""


def failure_code(error: Exception) -> tuple[str, bool]:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return f"http_{status}", status in {408, 429} or 500 <= status <= 599
    if isinstance(error, httpx.InvalidURL):
        return "invalid_endpoint", False
    if isinstance(error, httpx.TimeoutException):
        return "timeout", True
    if isinstance(error, httpx.RequestError):
        return "transport_error", True
    if isinstance(error, EmptySourceResponse):
        return "empty_response", True
    return "invalid_response", True


def call_source(operation: str, request: Callable[[], httpx.Response],
                decode: Callable[[httpx.Response], T], *, timeout_seconds: int,
                details: SourceRequest, inspect: Callable[[T], SourceResult],
                inputs: dict | None = None,
                accepted_statuses: tuple[int, ...] = (),
                summarize: Callable[[T], dict] | None = None) -> T:
    calls = _source_calls.get()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        http_status = None
        with span(operation, run_type="tool", inputs={
            **(inputs or {}), "attempt": attempt, "max_attempts": MAX_ATTEMPTS,
            "timeout_seconds": timeout_seconds,
        }) as output:
            try:
                response = request()
                http_status = response.status_code
                output["http_status"] = http_status
                if response.status_code not in accepted_statuses:
                    response.raise_for_status()
                result = decode(response)
            except (httpx.HTTPError, httpx.InvalidURL, AttributeError, KeyError, TypeError, ValueError) as error:
                code, retryable = failure_code(error)
                will_retry = retryable and attempt < MAX_ATTEMPTS
                output.update(status="failed", error_code=code, retryable=retryable, will_retry=will_retry)
                if will_retry:
                    output["retry_delay_ms"] = int(RETRY_DELAY_SECONDS * 1000)
                if calls is not None:
                    calls.append(SourceCall(operation=operation, request=details, attempt=attempt,
                                            httpStatus=http_status, errorCode=code, willRetry=will_retry))
                if not will_retry:
                    if code == "invalid_response":
                        raise ValueError("Invalid source response") from error
                    raise
            else:
                output.update(status="ok", will_retry=False)
                if summarize is not None:
                    output.update(summarize(result))
                if calls is not None:
                    calls.append(SourceCall(operation=operation, request=details, attempt=attempt,
                                            httpStatus=http_status, result=inspect(result)))
                return result
        sleep(RETRY_DELAY_SECONDS)
    raise AssertionError("Source retry loop exhausted without a result or exception")


def get_source(operation: str, endpoint: str, decode: Callable[[httpx.Response], T], *,
               inspect: Callable[[T], SourceResult], timeout_seconds: int,
               params: dict[str, str | int] | None = None,
               get: Callable[..., httpx.Response] | None = None,
               inputs: dict | None = None, accepted_statuses: tuple[int, ...] = (),
               summarize: Callable[[T], dict] | None = None) -> T:
    parameters = params if params is not None else {}
    send = get if get is not None else httpx.get
    return call_source(
        operation, lambda: send(endpoint, params=parameters, timeout=timeout_seconds), decode,
        timeout_seconds=timeout_seconds,
        details=SourceRequest(method="GET", endpoint=endpoint, parameters=parameters),
        inspect=inspect, inputs=inputs, accepted_statuses=accepted_statuses, summarize=summarize,
    )

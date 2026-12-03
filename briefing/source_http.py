"""Bounded calls for read-only source operations, with safe per-attempt diagnostics."""

from collections.abc import Callable
from time import sleep
from typing import TypeVar

import httpx

from briefing.telemetry import span

T = TypeVar("T")
MAX_ATTEMPTS = 2


class EmptySourceResponse(ValueError):
    """A valid response omitted the output required by the operation."""


def failure_code(error: Exception) -> tuple[str, bool]:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return f"http_{status}", status in {408, 429} or 500 <= status <= 599
    if isinstance(error, httpx.TimeoutException):
        return "timeout", True
    if isinstance(error, httpx.RequestError):
        return "transport_error", True
    if isinstance(error, EmptySourceResponse):
        return "empty_response", True
    return "invalid_response", True


def call_source(operation: str, request: Callable[[], httpx.Response],
                decode: Callable[[httpx.Response], T]) -> T:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        with span(operation, run_type="tool") as output:
            output.update(attempt=attempt, max_attempts=MAX_ATTEMPTS)
            try:
                response = request()
                output["http_status"] = response.status_code
                response.raise_for_status()
                result = decode(response)
            except (httpx.HTTPError, AttributeError, KeyError, TypeError, ValueError) as error:
                code, retryable = failure_code(error)
                will_retry = retryable and attempt < MAX_ATTEMPTS
                output.update(status="failed", error_code=code, will_retry=will_retry)
                if not will_retry:
                    if code == "invalid_response":
                        raise ValueError("Invalid source response") from error
                    raise
            else:
                output.update(status="ok", will_retry=False)
                return result
        sleep(0.25)
    raise AssertionError("Source retry loop exhausted without a result or exception")

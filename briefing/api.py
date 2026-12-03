import os
from functools import lru_cache
from hmac import compare_digest
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from briefing.contracts import RunRequest, RunView
from briefing.queue import RunLimitReached, RunQueue, state_dir

app = FastAPI(title="Adult asthma briefing")
bearer = HTTPBearer(auto_error=False)


def require_backend_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    token = os.getenv("BRIEFING_API_TOKEN")
    if token and (credentials is None or not compare_digest(credentials.credentials.encode(), token.encode())):
        raise HTTPException(status_code=401, detail="Unauthorized", headers={"WWW-Authenticate": "Bearer"})


runs = APIRouter(prefix="/runs", dependencies=[Depends(require_backend_token)])


@lru_cache(maxsize=4)
def queue_at(directory: Path) -> RunQueue:
    return RunQueue(directory / "runs.sqlite")


@app.get("/health")
def health() -> dict[str, str]:
    queue_at(state_dir())
    return {"status": "ok"}


@runs.post("", response_model=RunView, status_code=status.HTTP_202_ACCEPTED)
def start_run(request: RunRequest, response: Response) -> RunView:
    # Only exact aliases for the reviewed population can reach the queue.
    if request.condition.strip().casefold() not in {"asthma", "adult asthma"}:
        raise HTTPException(status_code=422, detail="This briefing supports adult asthma.")
    try:
        run = queue_at(state_dir()).enqueue(
            request.countyFips,
            str(request.requestId) if request.requestId else None,
            hourly_limit=20 if os.getenv("BRIEFING_API_TOKEN") else None,
        )
    except RunLimitReached:
        raise HTTPException(status_code=429, detail="The live briefing is at capacity. Try again later.") from None
    if run is None:
        raise HTTPException(status_code=409, detail="This run ID already belongs to a different request.")
    response.headers["Location"] = f"/runs/{run.id}"
    return run


@runs.get("/{run_id}", response_model=RunView)
def read_run(run_id: UUID, response: Response) -> RunView:
    run = queue_at(state_dir()).read(str(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Briefing run not found.")
    response.headers["Cache-Control"] = "no-store"
    return run


app.include_router(runs)

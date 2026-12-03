import os
from functools import lru_cache
from hmac import compare_digest
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from briefing.conditions import LOOKUP_PREFIX, PROFILES, available_profile, hosted, resolve_condition, scope_visible
from briefing.contracts import ConditionOption, ConditionResolution, RunRequest, RunView
from briefing.queue import RunLimitReached, RunQueue, state_dir

app = FastAPI(title="Condition briefing")
bearer = HTTPBearer(auto_error=False)


def require_backend_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    token = os.getenv("BRIEFING_API_TOKEN")
    if token and (credentials is None or not compare_digest(credentials.credentials.encode(), token.encode())):
        raise HTTPException(status_code=401, detail="Unauthorized", headers={"WWW-Authenticate": "Bearer"})


briefing_api = APIRouter(dependencies=[Depends(require_backend_token)])


@lru_cache(maxsize=4)
def queue_at(directory: Path) -> RunQueue:
    return RunQueue(directory / "runs.sqlite")


@app.get("/health")
def health() -> dict[str, str]:
    queue_at(state_dir())
    return {"status": "ok"}


@briefing_api.get("/conditions", response_model=ConditionResolution)
def find_conditions(q: str = Query(default="", max_length=180)) -> ConditionResolution:
    matched, profiles = resolve_condition(q)
    return ConditionResolution(
        status="matched" if matched and profiles else "needs_confirmation" if profiles else "unresolved",
        options=[
            ConditionOption(
                scope=profile.scope,
                coverage="pilot" if profile.scope.evidencePackVersion else "live_sources",
                countyBurden=profile.burden_measure is not None,
            )
            for profile in map(available_profile, profiles)
        ],
    )


@briefing_api.post("/runs", response_model=RunView, status_code=status.HTTP_202_ACCEPTED)
def start_run(request: RunRequest, response: Response) -> RunView:
    if request.conditionId:
        if request.conditionId.startswith(LOOKUP_PREFIX):
            _, options = resolve_condition(request.condition or "")
            profile = next((option for option in options if option.scope.conditionId == request.conditionId), None)
        elif request.condition is not None:
            raise HTTPException(status_code=422, detail="Submit a condition ID or a condition name.")
        else:
            profile = PROFILES.get(request.conditionId)
    elif request.condition:
        matched, options = resolve_condition(request.condition)
        profile = options[0] if matched else None
    else:
        profile = None
    if profile is None:
        raise HTTPException(status_code=422, detail="Confirm a condition before generating a brief.")
    profile = available_profile(profile)
    try:
        run = queue_at(state_dir()).enqueue(
            request.countyFips, profile.scope,
            request_id=str(request.requestId) if request.requestId else None,
            hourly_limit=20 if hosted() else None,
        )
    except RunLimitReached:
        raise HTTPException(status_code=429, detail="The live briefing is at capacity. Try again later.") from None
    if run is None:
        raise HTTPException(status_code=409, detail="This run ID already belongs to a different request.")
    response.headers["Location"] = f"/runs/{run.id}"
    return run


@briefing_api.get("/runs/{run_id}", response_model=RunView)
def read_run(run_id: UUID, response: Response) -> RunView:
    run = queue_at(state_dir()).read(str(run_id), scope_visible=scope_visible)
    if run is None:
        raise HTTPException(status_code=404, detail="Briefing run not found.")
    response.headers["Cache-Control"] = "no-store"
    return run


app.include_router(briefing_api)

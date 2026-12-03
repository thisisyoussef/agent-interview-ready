from functools import lru_cache
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Response, status

from briefing.conditions import PROFILES, resolve_condition
from briefing.contracts import ConditionOption, ConditionResolution, RunRequest, RunView
from briefing.queue import RunQueue, state_dir

app = FastAPI(title="Condition briefing")


@lru_cache(maxsize=4)
def queue_at(directory: Path) -> RunQueue:
    return RunQueue(directory / "runs.sqlite")


@app.get("/conditions", response_model=ConditionResolution)
def find_conditions(q: str = Query(default="", max_length=180)) -> ConditionResolution:
    matched, profiles = resolve_condition(q)
    return ConditionResolution(
        status="matched" if matched else "needs_confirmation" if profiles else "unresolved",
        options=[
            ConditionOption(
                scope=profile.scope,
                coverage="pilot" if profile.scope.evidencePackVersion else "registry_only",
                countyBurden=profile.burden_measure is not None,
            )
            for profile in profiles
        ],
    )


@app.post("/runs", response_model=RunView, status_code=status.HTTP_202_ACCEPTED)
def start_run(request: RunRequest, response: Response) -> RunView:
    if request.conditionId:
        profile = PROFILES.get(request.conditionId)
        if request.condition is not None:
            raise HTTPException(status_code=422, detail="Submit a condition ID or a condition name.")
    elif request.condition:
        matched, options = resolve_condition(request.condition)
        profile = options[0] if matched else None
    else:
        profile = None
    if profile is None:
        raise HTTPException(status_code=422, detail="Confirm a supported condition before generating a brief.")
    run = queue_at(state_dir()).enqueue(request.countyFips, profile.scope, request_id=str(request.requestId) if request.requestId else None)
    if run is None:
        raise HTTPException(status_code=409, detail="This run ID already belongs to a different request.")
    response.headers["Location"] = f"/runs/{run.id}"
    return run


@app.get("/runs/{run_id}", response_model=RunView)
def read_run(run_id: UUID, response: Response) -> RunView:
    run = queue_at(state_dir()).read(str(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Briefing run not found.")
    response.headers["Cache-Control"] = "no-store"
    return run

from functools import lru_cache
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response, status

from briefing.contracts import RunRequest, RunView
from briefing.queue import RunQueue, state_dir

app = FastAPI(title="Adult asthma briefing")


@lru_cache(maxsize=4)
def queue_at(directory: Path) -> RunQueue:
    return RunQueue(directory / "runs.sqlite")


@app.post("/runs", response_model=RunView, status_code=status.HTTP_202_ACCEPTED)
def start_run(request: RunRequest, response: Response) -> RunView:
    # Only exact aliases for the reviewed population can reach the queue.
    if request.condition.strip().casefold() not in {"asthma", "adult asthma"}:
        raise HTTPException(status_code=422, detail="This briefing supports adult asthma.")
    run = queue_at(state_dir()).enqueue(request.countyFips, str(request.requestId) if request.requestId else None)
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

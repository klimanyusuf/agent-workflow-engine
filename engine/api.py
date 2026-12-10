import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .engine import Engine, WorkflowError
from .store import RunStore
from .workflows import WORKFLOWS

store = RunStore(os.getenv("WORKFLOW_DB", "runs.db"))
engine = Engine(store, WORKFLOWS)
app = FastAPI(title="Agent workflow engine", version="0.1.0")


class StartIn(BaseModel):
    workflow: str
    input: dict


class DecisionIn(BaseModel):
    approved: bool
    approver: str


@app.post("/runs", status_code=201)
def start(body: StartIn) -> dict:
    try:
        return engine.start(body.workflow, body.input)
    except WorkflowError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    run = store.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@app.post("/runs/{run_id}/approve")
def approve(run_id: str, body: DecisionIn) -> dict:
    try:
        return engine.decide(run_id, body.approved, body.approver)
    except WorkflowError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/runs/{run_id}/resume")
def resume(run_id: str) -> dict:
    try:
        return engine.resume(run_id)
    except WorkflowError as e:
        raise HTTPException(status_code=409, detail=str(e))

"""Durable step engine.

A workflow is an ordered list of steps. After each step the engine checkpoints
(step index, context, history). A crash loses at most the step in progress, and
resume() continues from the last checkpoint without re-running finished steps.

Approval steps pause the run in `waiting_approval` until a human decides.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .store import RunStore

Step = Callable[[dict], dict]


@dataclass(frozen=True)
class StepDef:
    name: str
    fn: Step | None = None          # None means approval gate
    when: Callable[[dict], bool] | None = None  # optional condition; skipped if False


class WorkflowError(Exception):
    pass


class Engine:
    def __init__(self, store: RunStore, workflows: dict[str, list[StepDef]]) -> None:
        self.store = store
        self.workflows = workflows

    def start(self, workflow: str, input_: dict) -> dict:
        if workflow not in self.workflows:
            raise WorkflowError(f"unknown workflow {workflow}")
        run = self.store.create(workflow, input_)
        return self._advance(run["id"])

    def resume(self, run_id: str) -> dict:
        run = self._require(run_id)
        if run["status"] not in ("running", "failed"):
            raise WorkflowError(f"run is {run['status']}, not resumable")
        return self._advance(run_id)

    def decide(self, run_id: str, approved: bool, approver: str) -> dict:
        run = self._require(run_id)
        if run["status"] != "waiting_approval":
            raise WorkflowError("run is not waiting for approval")
        ctx = run["context"]
        ctx.setdefault("approvals", []).append({"approver": approver, "approved": approved})
        history = run["history"] + [{"step": "approval", "approved": approved, "by": approver}]
        if not approved:
            self.store.checkpoint(run_id, step_index=run["step_index"] + 1, context=ctx,
                                  history=history, status="rejected")
            return self._require(run_id)
        self.store.checkpoint(run_id, step_index=run["step_index"] + 1, context=ctx,
                              history=history, status="running")
        return self._advance(run_id)

    def _advance(self, run_id: str) -> dict:
        run = self._require(run_id)
        steps = self.workflows[run["workflow"]]
        i = run["step_index"]
        ctx, history = run["context"], run["history"]
        while i < len(steps):
            step = steps[i]
            if step.when and not step.when(ctx):
                history.append({"step": step.name, "skipped": True})
                i += 1
                continue
            if step.fn is None:
                self.store.checkpoint(run_id, step_index=i, context=ctx, history=history,
                                      status="waiting_approval")
                return self._require(run_id)
            try:
                output = step.fn(ctx)
            except Exception as e:  # noqa: BLE001 - any step failure is recorded, not lost
                self.store.checkpoint(run_id, step_index=i, context=ctx, history=history,
                                      status="failed", error=f"{step.name}: {type(e).__name__}: {e}")
                return self._require(run_id)
            ctx.setdefault("outputs", {})[step.name] = output
            history.append({"step": step.name, "ok": True})
            i += 1
            self.store.checkpoint(run_id, step_index=i, context=ctx, history=history, status="running")
        self.store.checkpoint(run_id, step_index=i, context=ctx, history=history, status="completed")
        return self._require(run_id)

    def _require(self, run_id: str) -> dict:
        run = self.store.get(run_id)
        if run is None:
            raise WorkflowError(f"run {run_id} not found")
        return run

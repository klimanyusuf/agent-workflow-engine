import pytest
from fastapi.testclient import TestClient

from engine.engine import Engine, StepDef, WorkflowError
from engine.store import RunStore
from engine.workflows import LEDGER, WORKFLOWS


@pytest.fixture(autouse=True)
def clear_ledger():
    LEDGER.clear()
    yield


def make_engine(workflows=WORKFLOWS):
    return Engine(RunStore(":memory:"), workflows)


def test_small_refund_completes_without_approval():
    eng = make_engine()
    run = eng.start("refund_order", {"order_id": "o1", "amount": 40})
    assert run["status"] == "completed"
    assert LEDGER == [{"order_id": "o1", "amount": 40.0}]


def test_large_refund_waits_then_completes_on_approval():
    eng = make_engine()
    run = eng.start("refund_order", {"order_id": "o2", "amount": 250})
    assert run["status"] == "waiting_approval"
    assert LEDGER == []  # nothing issued while waiting
    done = eng.decide(run["id"], approved=True, approver="alice")
    assert done["status"] == "completed"
    assert LEDGER == [{"order_id": "o2", "amount": 250.0}]


def test_rejected_refund_never_issues():
    eng = make_engine()
    run = eng.start("refund_order", {"order_id": "o3", "amount": 500})
    out = eng.decide(run["id"], approved=False, approver="bob")
    assert out["status"] == "rejected" and LEDGER == []


def test_crash_then_resume_does_not_repeat_finished_steps():
    calls = {"a": 0, "b": 0}
    state = {"crash_once": True}

    def a(ctx):
        calls["a"] += 1
        return {"x": 1}

    def b(ctx):
        calls["b"] += 1
        if state["crash_once"]:
            state["crash_once"] = False
            raise ConnectionError("worker killed")
        return {"y": 2}

    eng = make_engine({"w": [StepDef("a", a), StepDef("b", b)]})
    run = eng.start("w", {})
    assert run["status"] == "failed" and "ConnectionError" in run["error"]
    assert calls == {"a": 1, "b": 1}

    fixed = eng.resume(run["id"])
    assert fixed["status"] == "completed"
    assert calls == {"a": 1, "b": 2}  # step a was NOT re-run after the checkpoint


def test_conditional_step_is_skipped_and_recorded():
    eng = make_engine({"w": [StepDef("only_if_big", lambda c: {"ok": 1}, when=lambda c: False)]})
    run = eng.start("w", {})
    assert run["status"] == "completed"
    assert run["history"] == [{"step": "only_if_big", "skipped": True}]


def test_cannot_decide_a_run_that_is_not_waiting():
    eng = make_engine()
    run = eng.start("refund_order", {"order_id": "o4", "amount": 5})
    with pytest.raises(WorkflowError):
        eng.decide(run["id"], approved=True, approver="x")


def test_unknown_workflow_rejected():
    with pytest.raises(WorkflowError):
        make_engine().start("nope", {})


def test_api_flow_end_to_end():
    from engine import api

    client = TestClient(api.app)
    r = client.post("/runs", json={"workflow": "refund_order", "input": {"order_id": "api-1", "amount": 300}})
    assert r.status_code == 201
    run_id = r.json()["id"]
    assert r.json()["status"] == "waiting_approval"
    ok = client.post(f"/runs/{run_id}/approve", json={"approved": True, "approver": "carol"})
    assert ok.json()["status"] == "completed"
    assert client.get(f"/runs/{run_id}").json()["status"] == "completed"
    assert client.get("/runs/missing").status_code == 404

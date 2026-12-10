# agent-workflow-engine

A durable workflow engine for multi-step AI and business processes. Each step result is checkpointed. A crash resumes from the last checkpoint, and a human approval gate can pause a run for days.

## Why it exists

Agent loops that live in one process lose all progress on a crash, and a side effect such as a refund can run twice on retry. This engine makes progress durable and records side effects, so a resumed run never repeats a completed step.

## Concepts

- **Workflow:** an ordered list of steps. A step can be skipped by a condition.
- **Checkpoint:** after each step the index, context and history are saved.
- **Approval gate:** a step with no function. The run sits in `waiting_approval` until `POST /runs/{id}/approve`.
- **Failure:** a step exception marks the run `failed` with the error. `POST /runs/{id}/resume` retries from that step.

## Run

```bash
pip install -r requirements.txt
pytest -q
uvicorn engine.api:app --reload
```

Example:

```bash
curl -XPOST localhost:8000/runs -H 'content-type: application/json' \
  -d '{"workflow":"refund_order","input":{"order_id":"o1","amount":250}}'
```

## Guarantees and limits

- **At-most-once per completed step.** Resume starts at the first unfinished step. A step that crashed mid-way is re-run, so steps with external effects need their own idempotency key. The example workflow does not implement one, and that is a real gap to fix before production.
- **Single-writer assumption.** There is no lease on a run. Two workers resuming the same run would race. The store is SQLite, which is single-node.
- **Approval timeouts** are not implemented.

## Design notes

- Context is JSON, so steps must return serializable output.
- Steps read earlier outputs from `ctx["outputs"]`, which keeps the data flow visible in the checkpoint.

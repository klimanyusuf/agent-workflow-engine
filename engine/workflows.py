"""Example workflow: refund an order. Large refunds need a human approver.

Side effects are recorded in LEDGER so tests can prove a step ran exactly once.
"""
from __future__ import annotations

from .engine import StepDef

LEDGER: list[dict] = []
APPROVAL_THRESHOLD = 100.0


def validate_order(ctx: dict) -> dict:
    order = ctx["input"]
    if order.get("amount", 0) <= 0:
        raise ValueError("amount must be positive")
    return {"order_id": order["order_id"], "amount": order["amount"]}


def compute_refund(ctx: dict) -> dict:
    amt = ctx["outputs"]["validate_order"]["amount"]
    return {"refund_amount": round(amt, 2)}


def issue_refund(ctx: dict) -> dict:
    ref = ctx["outputs"]["compute_refund"]["refund_amount"]
    order_id = ctx["outputs"]["validate_order"]["order_id"]
    LEDGER.append({"order_id": order_id, "amount": ref})  # the external side effect
    return {"refunded": ref}


WORKFLOWS = {
    "refund_order": [
        StepDef("validate_order", validate_order),
        StepDef("compute_refund", compute_refund),
        StepDef("manager_approval", None,
                when=lambda ctx: ctx["outputs"]["compute_refund"]["refund_amount"] > APPROVAL_THRESHOLD),
        StepDef("issue_refund", issue_refund),
    ],
}

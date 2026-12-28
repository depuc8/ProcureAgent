"""Procurement policy engine: approve / needs_approval / reject.

reject          any hard rule fails
needs_approval  no hard failure, but someone must sign off
approve         within the auto-approval limit with no escalation trigger
"""

from __future__ import annotations

import json
from pathlib import Path

from money import fmt

_HARD = ("max_single_po", "min_vendor_rating", "reject_contract_risk_at_or_above")
_RULES = ("non_preferred_escalates_above", "preferred_price_tolerance_pct",
          "contract_risk_requires_legal_at_or_above", "missing_contract_requires_legal")
_ROLES = ("procurement", "legal")


def load(path: str) -> dict:
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(p, dict):
        raise ValueError("Policy file must be a JSON object.")
    missing = [k for k in ("version", "currency", "approval_tiers") if not p.get(k)]
    for section, keys in (("hard_limits", _HARD), ("vendor_rules", _RULES), ("escalation_roles", _ROLES)):
        missing += [f"{section}.{k}" for k in keys if k not in (p.get(section) or {})]
    if missing:
        raise ValueError(f"Policy file is missing: {', '.join(missing)}")
    limits = [t["up_to"] for t in p["approval_tiers"]]
    if limits != sorted(limits):
        raise ValueError("approval_tiers must be in ascending order of up_to.")
    return p


def evaluate(request: dict, vendor: dict, contract: dict | None, shortlist: list[dict], policy: dict) -> dict:
    """contract is None when there is no contract on file."""
    hard, rules, roles = policy["hard_limits"], policy["vendor_rules"], policy["escalation_roles"]
    qty, total = request["quantity"], vendor["total_price"]

    def cash(x: float) -> str:
        return fmt(x, request["currency"])

    rejections: list[str] = []
    escalations: list[str] = []
    conditions: list[str] = []
    approvers: list[str] = []

    # --- hard rules
    if total > request["budget"]:
        rejections.append(f"Total {cash(total)} exceeds the budget of {cash(request['budget'])}.")
    if total > hard["max_single_po"]:
        rejections.append(f"Total {cash(total)} exceeds the single-PO limit of {cash(hard['max_single_po'])}.")
    if vendor["rating"] is not None and vendor["rating"] < hard["min_vendor_rating"]:
        rejections.append(f"Rating {vendor['rating']} is below the policy minimum of {hard['min_vendor_rating']}.")
    if vendor["delivery_days"] > request["max_delivery_days"]:
        rejections.append(f"Delivery in {vendor['delivery_days']} days misses the "
                          f"{request['max_delivery_days']}-day requirement.")
    held = {c.lower() for c in vendor["certifications"]}
    lacking = [c for c in request["required_certifications"] if c.lower() not in held]
    if lacking:
        rejections.append(f"Missing required certification(s): {', '.join(lacking)}.")
    if qty < vendor["min_order_qty"]:
        rejections.append(f"Quantity {qty} is below the vendor minimum order of {vendor['min_order_qty']}.")
    risk = contract["risk_score"] if contract else None
    if risk is not None and risk >= hard["reject_contract_risk_at_or_above"]:
        rejections.append(f"Contract risk {risk}/5 is unacceptable; renegotiate before proceeding.")
    tier = next((t for t in policy["approval_tiers"] if total <= t["up_to"]), None)
    if tier is None:
        rejections.append(f"Total {cash(total)} is above the highest approval tier.")

    # --- escalations
    if tier and tier["approver"]:
        approvers.append(tier["approver"])
        escalations.append(f"{cash(total)} needs {tier['approver']} approval (tier up to {cash(tier['up_to'])}).")
    if vendor["rating"] is None:
        approvers.append(roles["procurement"])
        escalations.append("No vendor rating supplied, so the minimum-rating rule could not be checked.")
        conditions.append("Verify the vendor's track record before raising a PO.")
    if not vendor["is_preferred"]:
        ceiling = vendor["unit_price"] * (1 + rules["preferred_price_tolerance_pct"] / 100)
        alternative = next((v for v in shortlist if v["is_preferred"] and v["vendor_id"] != vendor["vendor_id"]
                            and v["unit_price"] <= ceiling), None)
        why = (f"preferred vendor {alternative['name']} is within {rules['preferred_price_tolerance_pct']}% of this price"
               if alternative else
               f"order exceeds {cash(rules['non_preferred_escalates_above'])}"
               if total > rules["non_preferred_escalates_above"] else None)
        if why:
            approvers.append(roles["procurement"])
            escalations.append(f"Non-preferred vendor: {why}.")
            conditions.append("Attach a written justification for choosing a non-preferred vendor.")
    if contract is None:
        if rules["missing_contract_requires_legal"]:
            approvers.append(roles["legal"])
            escalations.append("No contract on file.")
            conditions.append("Obtain and review a contract before raising a PO.")
    elif risk >= rules["contract_risk_requires_legal_at_or_above"]:
        approvers.append(roles["legal"])
        escalations.append(f"Contract risk {risk}/5.")
        conditions.append("Legal must sign off on, or negotiate, the flagged clauses before a PO.")
    elif risk >= rules.get("contract_risk_advisory_at", 6):
        conditions.append("Advisory: have Legal look at the flagged clauses before a PO.")

    approvers = [] if rejections else list(dict.fromkeys(approvers))
    decision = "reject" if rejections else "needs_approval" if approvers else "approve"
    return {
        "vendor_name": vendor["name"], "decision": decision,
        "label": f"needs approval from: {', '.join(approvers)}" if approvers else decision,
        "required_approvers": approvers, "total_price": total, "total_formatted": cash(total),
        "reasons": rejections or escalations or ["Within the auto-approval limit with no escalation trigger."],
        "conditions": [] if rejections else conditions, "contract_risk": risk,
        "policy_version": policy["version"],
    }

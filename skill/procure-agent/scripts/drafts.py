"""Fact-check a written recommendation against the recorded state."""

from __future__ import annotations

import re

from money import find_amounts, fmt


def _known_amounts(state: dict) -> set[float]:
    req, short, policy = state["request"], state["shortlist"], state["policy"]
    known = {req["budget"], policy["hard_limits"]["max_single_po"],
             policy["vendor_rules"]["non_preferred_escalates_above"]}
    known |= {t["up_to"] for t in policy["approval_tiers"]}
    for a in short:
        known |= {a["unit_price"], a["total_price"], abs(req["budget"] - a["total_price"])}
        for b in short:  # savings and price differences
            known |= {abs(a["unit_price"] - b["unit_price"]), abs(a["total_price"] - b["total_price"])}
    for finding in state["contract_findings"].values():  # quotes were verified against the contract
        for item in [*finding["clauses"].values(), *finding["other_risks"]]:
            known |= set(find_amounts(item["quote"], req["currency"]))
    return known


def _close(x: float, y: float) -> bool:
    return abs(x - y) <= max(1.0, 0.006 * y)  # allows quoted roundings such as ₹29.95 L


def check(state: dict, draft: str) -> list[str]:
    if not draft.strip():
        return ["The draft is empty."]
    low, req, currency = draft.lower(), state["request"], state["request"]["currency"]
    amounts = find_amounts(draft, currency)
    issues = []

    if not any(_close(a, req["budget"]) for a in amounts):
        issues.append(f"Draft does not state the budget ({fmt(req['budget'], currency)}).")
    if state["policy"].get("is_example") and "example policy" not in low:
        issues.append('Draft must disclose that an "example policy" was used, not the organisation\'s own.')
    if state["relaxed"] and "relax" not in low:
        issues.append(f"Draft does not say these constraints were relaxed: {', '.join(state['relaxed'])}.")
    for v in state["shortlist"]:
        if v["name"].lower() not in low:
            issues.append(f"Draft omits shortlisted vendor {v['name']}.")

    rec_id = state["recommended_vendor_id"]
    if rec_id is None:
        if not re.search(r"reject|no vendor|not recommend|no recommendation", low):
            issues.append("No vendor is recommended, but the draft does not explain why.")
    else:
        rec = next(v for v in state["shortlist"] if v["vendor_id"] == rec_id)
        decision = state["decisions"][rec_id]
        if not any(_close(a, rec["total_price"]) for a in amounts):
            issues.append(f"Draft does not state the total {fmt(rec['total_price'], currency)} for {rec['name']}.")
        for approver in decision["required_approvers"]:
            if approver.lower() not in low:
                issues.append(f"Draft omits required approver: {approver}.")
        if "approv" not in low:
            issues.append("Draft does not state the approval outcome.")
        risk = decision["contract_risk"]
        if risk is None and "no contract" not in low:
            issues.append(f"{rec['name']} has no contract on file; the draft must say so.")
        if risk is not None and not re.search(rf"\b{risk}\s*/\s*5\b", draft):
            issues.append(f"Draft does not state the contract risk score {risk}/5 for {rec['name']}.")

    known = _known_amounts(state)
    for amount in sorted(set(amounts)):
        if amount and not any(_close(amount, k) for k in known):
            issues.append(f"Unsupported figure: {fmt(amount, currency)} matches nothing in the recorded data.")
    return issues

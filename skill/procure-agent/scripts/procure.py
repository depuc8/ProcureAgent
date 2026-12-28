#!/usr/bin/env python3
"""ProcureAgent command line: the deterministic half of the procure-agent skill.

The agent reads documents and writes prose. This script ranks vendors, scores
contract risk, applies the approval policy and fact-checks the draft.
Python 3.9+, standard library only. No network access. It reads the files it is
given and writes only the --state file.

    shortlist        filter and rank vendors from a CSV; starts a new state file
    swap             replace one shortlisted vendor with a cheaper one
    record-contract  score a contract from extracted clause facts + quotes
    decide           apply the approval policy to every shortlisted vendor
    recommend        choose the vendor to recommend (refuses rejected vendors)
    check-draft      compare the written recommendation with the recorded facts
    show             print the state file
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import contracts
import drafts
import money
import policy as policy_mod
import vendors as vendors_mod


class UserError(Exception):
    """A problem with the inputs that the agent or user can fix."""


def load_state(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise UserError(f"State file {path} not found. Run `shortlist` first.")
    return json.loads(p.read_text(encoding="utf-8"))


def save_state(path: str, state: dict) -> None:
    Path(path).write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def find_vendor(state: dict, vendor_id: str) -> dict:
    for v in state["shortlist"]:
        if v["vendor_id"] == vendor_id:
            return v
    raise UserError(f"{vendor_id} is not on the shortlist: {[v['vendor_id'] for v in state['shortlist']]}")


def cmd_shortlist(a) -> dict:
    policy = policy_mod.load(a.policy)
    currency = (a.currency or policy["currency"]).upper()
    if currency != policy["currency"].upper():
        raise UserError(f"Request is in {currency} but the policy thresholds are in {policy['currency']}. "
                        "Use a policy file in the same currency; do not convert silently.")
    budget = money.parse(a.budget)
    if budget is None or budget <= 0 or a.quantity < 1 or a.days < 1:
        raise UserError("budget, quantity and days must all be positive.")
    all_vendors = vendors_mod.load_csv(a.vendors)
    categories = sorted({v["category"] for v in all_vendors})
    category = vendors_mod.resolve_category(a.category, categories)
    if category is None:
        raise UserError(f"Unknown category {a.category!r}. Categories in the file: {categories}")
    request = {
        "category": category, "quantity": a.quantity, "budget": budget, "currency": currency,
        "max_delivery_days": a.days, "min_rating": policy["hard_limits"]["min_vendor_rating"],
        "required_certifications": [c.strip() for c in a.certs.split(",") if c.strip()],
    }
    relax = {r.strip() for r in a.relax.split(",") if r.strip()}
    unknown = relax - set(vendors_mod.CONSTRAINTS)
    if unknown:
        raise UserError(f"Unknown --relax value(s) {sorted(unknown)}; choose from {list(vendors_mod.CONSTRAINTS)}")

    pool = [v for v in all_vendors if v["contract_file"]] if a.require_contract else all_vendors
    candidates = vendors_mod.search(pool, request, relax)
    shortlist = vendors_mod.rank(candidates, request, a.top)
    state = {
        "request": request, "relaxed": sorted(relax), "policy": policy,
        "vendors_file": str(Path(a.vendors).resolve()), "shortlist": shortlist,
        "contract_findings": {}, "decisions": {}, "recommended_vendor_id": None,
    }
    save_state(a.state, state)
    out = {"request": request, "relaxed": sorted(relax), "candidates_considered": len(candidates),
           "shortlist": shortlist}
    if len(shortlist) < a.top:
        out["would_qualify_if_relaxed"] = {
            c: len(vendors_mod.search(pool, request, relax | {c}))
            for c in vendors_mod.CONSTRAINTS if c not in relax}
        if a.require_contract:
            out["would_qualify_without_contract_requirement"] = len(vendors_mod.search(all_vendors, request, relax))
    if policy.get("is_example"):
        out["warning"] = "This is the bundled EXAMPLE policy, not the user's own. The draft must say so."
    return out


def cmd_swap(a) -> dict:
    state = load_state(a.state)
    request, shortlist = state["request"], state["shortlist"]
    if not 1 <= a.position <= len(shortlist):
        raise UserError(f"position must be between 1 and {len(shortlist)}.")
    old = shortlist[a.position - 1]
    on_list = {v["vendor_id"] for v in shortlist}
    pool = [v for v in vendors_mod.load_csv(state["vendors_file"])
            if v["vendor_id"] not in on_list and v["unit_price"] < old["unit_price"]]
    ranked = vendors_mod.rank(vendors_mod.search(pool, request, set(state["relaxed"])), request, 1)
    if not ranked:
        return {"swapped": False, "message": f"No cheaper vendor than {old['name']} meets the constraints."}
    new = {**ranked[0], "rank": a.position}
    shortlist[a.position - 1] = new
    state["contract_findings"].pop(old["vendor_id"], None)
    state["decisions"], state["recommended_vendor_id"] = {}, None  # shortlist changed: decide again
    save_state(a.state, state)
    saving = (old["unit_price"] - new["unit_price"]) * request["quantity"]
    return {"swapped": True, "removed": old["name"], "added": new,
            "total_saving": money.fmt(saving, request["currency"]),
            "next": "Review the new vendor's contract if it has one, then run decide again."}


def cmd_record_contract(a) -> dict:
    state = load_state(a.state)
    vendor = find_vendor(state, a.vendor)
    text = Path(a.contract).read_text(encoding="utf-8", errors="replace")
    facts = json.loads(Path(a.facts).read_text(encoding="utf-8"))
    finding = contracts.assess(facts, text)
    state["contract_findings"][vendor["vendor_id"]] = finding
    state["decisions"], state["recommended_vendor_id"] = {}, None
    save_state(a.state, state)
    return {"vendor_id": vendor["vendor_id"], **finding}


def cmd_decide(a) -> dict:
    state = load_state(a.state)
    if not state["shortlist"]:
        raise UserError("The shortlist is empty; there is nothing to decide.")
    unreviewed = [v["vendor_id"] for v in state["shortlist"]
                  if v["contract_file"] and v["vendor_id"] not in state["contract_findings"]]
    if unreviewed:
        raise UserError(f"Contract on file but not reviewed for {unreviewed}. Run record-contract for each first.")
    state["decisions"] = {
        v["vendor_id"]: policy_mod.evaluate(state["request"], v, state["contract_findings"].get(v["vendor_id"]),
                                            state["shortlist"], state["policy"])
        for v in state["shortlist"]}
    state["recommended_vendor_id"] = None
    save_state(a.state, state)
    return {"decisions": state["decisions"],
            "eligible": [k for k, d in state["decisions"].items() if d["decision"] != "reject"]}


def cmd_recommend(a) -> dict:
    state = load_state(a.state)
    vendor = find_vendor(state, a.vendor)
    decision = state["decisions"].get(a.vendor)
    if decision is None:
        raise UserError("No policy decision recorded. Run decide first.")
    if decision["decision"] == "reject":
        raise UserError(f"{vendor['name']} was rejected by policy and cannot be recommended: {decision['reasons']}")
    state["recommended_vendor_id"] = a.vendor
    save_state(a.state, state)
    return {"recommended": vendor["name"], "decision": decision["label"], "total": decision["total_formatted"],
            "conditions": decision["conditions"]}


def cmd_check_draft(a) -> dict:
    issues = drafts.check(load_state(a.state), Path(a.draft).read_text(encoding="utf-8"))
    return {"passed": not issues, "issues": issues}


def cmd_show(a) -> dict:
    return load_state(a.state)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        s = sub.add_parser(name)
        s.add_argument("--state", required=True, help="path of the JSON state file for this purchase")
        s.set_defaults(fn=fn)
        return s

    s = add("shortlist", cmd_shortlist)
    s.add_argument("--vendors", required=True, help="vendor CSV")
    s.add_argument("--policy", required=True, help="policy JSON")
    s.add_argument("--category", required=True)
    s.add_argument("--quantity", required=True, type=int)
    s.add_argument("--budget", required=True, help="total budget, e.g. 4000000, 40L, 1.5cr, 50k")
    s.add_argument("--days", required=True, type=int, help="latest acceptable delivery, in days")
    s.add_argument("--certs", default="", help="comma-separated required certifications")
    s.add_argument("--currency", default="", help="ISO code; must match the policy file")
    s.add_argument("--relax", default="", help="comma-separated: " + ", ".join(vendors_mod.CONSTRAINTS))
    s.add_argument("--require-contract", action="store_true", help="only vendors with a contract on file")
    s.add_argument("--top", type=int, default=3)

    s = add("swap", cmd_swap)
    s.add_argument("--position", required=True, type=int, help="1-based shortlist position to replace")

    s = add("record-contract", cmd_record_contract)
    s.add_argument("--vendor", required=True)
    s.add_argument("--contract", required=True, help="contract as a plain-text file")
    s.add_argument("--facts", required=True, help="JSON of clause facts (see references/contract-rubric.md)")

    add("decide", cmd_decide)
    add("recommend", cmd_recommend).add_argument("--vendor", required=True)
    add("check-draft", cmd_check_draft).add_argument("--draft", required=True)
    add("show", cmd_show)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        result = a.fn(a)
    except (UserError, ValueError, OSError) as e:  # JSONDecodeError is a ValueError
        print(json.dumps({"status": "error", "error": str(e)}, indent=2, ensure_ascii=False))
        return 1
    print(json.dumps({"status": "ok", **result}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

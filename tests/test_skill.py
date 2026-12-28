"""The packaged agent skill in skill/procure-agent, driven through its CLI as an agent would."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.contract_scanner import scan_contract

SKILL = Path(__file__).resolve().parent.parent / "skill" / "procure-agent"
SAMPLE = SKILL / "assets" / "sample"
INR = SKILL / "assets" / "policy.example-inr.json"

FACTS = {
    "V0002": {
        "auto_renewal": {"present": True, "term_months": 12, "notice_days": 60,
                         "quote": "automatically renew for successive renewal terms of 12 months each"},
        "liability_cap": {"type": "capped", "percent_of_annual_fees": 100,
                          "quote": "is limited to 100% of the fees paid or payable"},
        "payment_terms": {"net_days": 45, "late_interest_percent_per_month": 1,
                          "quote": "pay each undisputed invoice within 45 days of receipt"},
        "termination": {"convenience": True, "notice_days": 30,
                        "quote": "for convenience by giving 30 days\u2019 written\nnotice"},
    },
    "V0003": {
        "auto_renewal": {"present": True, "term_months": 36, "notice_days": 180,
                         "quote": "automatically renew for successive renewal terms of 36 months each"},
        "liability_cap": {"type": "capped", "percent_of_annual_fees": 10,
                          "quote": "is limited to 10% of the fees paid or payable"},
        "payment_terms": {"net_days": 15, "late_interest_percent_per_month": 3,
                          "quote": "pay each undisputed invoice within 15 days of receipt"},
        "termination": {"convenience": False},
    },
    "V0005": {
        "auto_renewal": {"present": False},
        "liability_cap": {"type": "capped", "percent_of_annual_fees": 150,
                          "quote": "is limited to 150% of the fees paid or payable"},
        "payment_terms": {"advance_percent": 100, "quote": "shall pay 100% of the order value in advance"},
        "termination": {"convenience": True, "notice_days": 30,
                        "quote": "for convenience by giving 30 days' written notice"},
    },
}


class Run:
    def __init__(self, tmp: Path):
        self.tmp, self.state = tmp, tmp / "run.json"

    def __call__(self, cmd: str, *args, ok: bool = True) -> dict:
        p = subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "procure.py"), cmd,
                            "--state", str(self.state), *map(str, args)], capture_output=True, text=True, cwd=self.tmp)
        assert p.returncode == (0 if ok else 1), p.stdout + p.stderr
        return json.loads(p.stdout)

    def shortlist(self, budget="40L", quantity=50, days=21, vendors=SAMPLE / "vendors.csv", policy=INR, *extra, ok=True):
        return self("shortlist", "--vendors", vendors, "--policy", policy, "--category", "laptop",
                    "--quantity", quantity, "--budget", budget, "--days", days, *extra, ok=ok)

    def contract(self, vid: str, facts: dict | None = None, ok=True) -> dict:
        f = self.tmp / f"{vid}.json"
        f.write_text(json.dumps(facts or FACTS[vid]), encoding="utf-8")
        return self("record-contract", "--vendor", vid, "--contract", SAMPLE / "contracts" / f"{vid}.txt",
                    "--facts", f, ok=ok)

    def draft(self, text: str) -> list[str]:
        f = self.tmp / "draft.md"
        f.write_text(text, encoding="utf-8")
        return self("check-draft", "--draft", f)["issues"]


@pytest.fixture
def run(tmp_path):
    return Run(tmp_path)


CONTRACTED = (SAMPLE / "vendors.csv", INR, "--require-contract")


def _ids(out):
    return [v["vendor_id"] for v in out["shortlist"]]


GOOD_DRAFT = """Recommend Bluepeak Systems India Pvt Ltd at ₹34,45,000 (budget ₹40L). Contract risk 2/5.
Needs approval from: Finance Director. Rejected: Nimbus Devices Ltd at ₹29.95 L.
Also compared: {other}. Based on an example policy."""


def test_full_workflow(run):
    assert "V0075" in _ids(run.shortlist())  # cheapest, but no contract on file
    out = run.shortlist("40L", 50, 21, *CONTRACTED)
    assert "EXAMPLE" in out["warning"]
    assert set(_ids(out)) == {"V0002", "V0003", "V0005"}
    assert "not reviewed" in run("decide", ok=False)["error"]
    for vid in _ids(out):
        run.contract(vid)
    decisions = run("decide")["decisions"]
    assert decisions["V0002"]["required_approvers"] == ["Finance Director"]
    assert decisions["V0003"]["decision"] == "reject"
    assert "rejected by policy" in run("recommend", "--vendor", "V0003", ok=False)["error"]
    run("recommend", "--vendor", "V0002")
    assert run.draft(GOOD_DRAFT.format(other="Orion Digital Supply LLP")) == []
    bad = " ".join(run.draft("Buy Bluepeak Systems India Pvt Ltd for ₹31,11,111."))
    for expected in ("budget", "example policy", "Nimbus", "total", "Finance Director", "2/5", "Unsupported figure"):
        assert expected in bad


@pytest.mark.parametrize("vid", FACTS)
def test_rubric_matches_the_original_scanner(run, vid):
    run.shortlist("40L", 50, 21, *CONTRACTED)
    got = run.contract(vid)
    original = scan_contract((SAMPLE / "contracts" / f"{vid}.txt").read_text(encoding="utf-8"))
    assert {k: c["severity"] for k, c in got["clauses"].items()} == {f.clause: f.severity for f in original.flags}
    assert got["risk_score"] == original.baseline_score


def test_contract_facts_are_verified(run):
    run.shortlist("40L", 50, 21, *CONTRACTED)

    def error(**change):
        return run.contract("V0002", {**FACTS["V0002"], **change}, ok=False)["error"]

    assert "not found" in error(liability_cap={"type": "uncapped", "quote": "The Supplier's liability is unlimited."})
    assert "required" in error(liability_cap={"type": "uncapped"})
    assert "adjustment must be" in error(adjustment=-2, adjustment_reason="x")
    assert "adjustment_reason" in error(adjustment=1)
    assert "not found" in error(other_risks=[{"risk": "exclusivity", "quote": "Buyer shall purchase only from Supplier"}])


def test_swap_clears_decisions_and_needs_legal(run):
    out = run.shortlist("40L", 50, 21, *CONTRACTED)
    position = _ids(out).index("V0003") + 1
    for vid in _ids(out):
        run.contract(vid)
    run("decide")
    swapped = run("swap", "--position", position)
    assert swapped["added"]["vendor_id"] == "V0075" and "₹5,25,000" in swapped["total_saving"]
    state = run("show")
    assert state["decisions"] == {} and "V0003" not in state["contract_findings"]
    assert "Legal Counsel" in run("decide")["decisions"]["V0075"]["required_approvers"]


def test_nothing_qualifies_then_relaxed_vendors_are_still_rejected(run):
    out = run.shortlist("10L")
    assert out["shortlist"] == [] and out["would_qualify_if_relaxed"]["price"] == 4
    out = run.shortlist("10L", 50, 21, SAMPLE / "vendors.csv", INR, "--relax", "price")
    for vid in _ids(out):
        if vid in FACTS:
            run.contract(vid)
    assert run("decide")["eligible"] == []
    assert any("relaxed" in i for i in run.draft("No vendor."))


def test_auto_approve_and_unrated_vendor(run, tmp_path):
    csv = tmp_path / "v.csv"
    csv.write_text("vendor_id,name,category,unit_price,delivery_days,rating,is_preferred\n"
                   "A,Acme,Laptops,1000.50,5,4.5,yes\nB,Beta,Laptops,900,5,,yes\n", encoding="utf-8")
    p = json.loads((SKILL / "assets" / "policy.example-usd.json").read_text())
    p["vendor_rules"]["missing_contract_requires_legal"] = False
    policy = tmp_path / "p.json"
    policy.write_text(json.dumps(p))
    run.shortlist("2500", 2, 10, csv, policy)
    decisions = run("decide")["decisions"]
    assert decisions["A"]["decision"] == "approve" and decisions["A"]["total_formatted"] == "$2,001"
    assert decisions["B"]["required_approvers"] == ["Procurement Head"]


def test_bad_inputs_are_reported(run, tmp_path):
    csv = tmp_path / "v.csv"
    csv.write_text("vendor_id,name,category,unit_price,delivery_days\nA,Acme,Laptops,,5\n")
    assert "row 2: missing unit_price" in run.shortlist(vendors=csv, ok=False)["error"]
    extra = (SAMPLE / "vendors.csv", INR, "--currency", "USD")
    assert "USD" in run.shortlist("40L", 50, 21, *extra, ok=False)["error"]
    assert "positive" in run.shortlist("lots", ok=False)["error"]


def test_package_meets_marketplace_rules():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    front = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", text)
    assert front and front[1] == SKILL.name and len(front[2]) <= 1024
    assert ": " not in front[2]  # would be invalid unquoted YAML
    for ref in set(re.findall(r"(?:references|assets)/[\w./-]+\.\w+", text)):
        assert (SKILL / ref).is_file(), ref
    for f in SKILL.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts:
            assert "http" not in f.read_text(encoding="utf-8").lower(), f"external link in {f}"

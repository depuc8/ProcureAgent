"""Contract risk scoring from clause facts.

The agent reads the contract and supplies facts plus a verbatim quote for each
clause. This module checks that every quote really is in the contract, then
applies the rubric in references/contract-rubric.md. 1 = safe, 5 = very risky.
"""

from __future__ import annotations

import math
import re

CLAUSES = ("auto_renewal", "liability_cap", "payment_terms", "termination")
MIN_QUOTE_CHARS = 20
_TYPOGRAPHY = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                             "\u2013": "-", "\u2014": "-", "\u00a0": " "})


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_TYPOGRAPHY)).strip().lower()


def _cap(n: int) -> int:
    return max(1, min(5, n))


def _num(clause: dict, key: str, default: float | None = None) -> float | None:
    value = clause.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1e9:
        raise ValueError(f"{key} must be a non-negative number or null, got {value!r}")
    return value


def _flag(clause: dict, key: str) -> bool:
    if not isinstance(clause.get(key), bool):
        raise ValueError(f"{key} must be true or false")
    return clause[key]


def _auto_renewal(c: dict) -> tuple[int, str, bool]:
    if not _flag(c, "present"):
        return 1, "no auto-renewal", False
    months, notice = _num(c, "term_months"), _num(c, "notice_days")
    if months is None or notice is None:
        return 3, "auto-renews; term or notice period not stated", True
    severity = _cap(2 + (months > 12) + (months >= 36) + (notice > 60) + (notice > 120))
    return severity, f"auto-renews for {months:g} months; {notice:g} days' notice to opt out", True


def _liability_cap(c: dict) -> tuple[int, str, bool]:
    kind = c.get("type")
    if kind == "absent":
        return 3, "no liability clause", False
    if kind == "uncapped":
        return 1, "supplier liability uncapped", True
    if kind != "capped":
        raise ValueError("type must be capped, uncapped or absent")
    pct = _num(c, "percent_of_annual_fees")
    if pct is None:
        return 3, "supplier liability capped; cannot be expressed as % of annual fees", True
    severity = 1 if pct >= 150 else 2 if pct >= 100 else 3 if pct >= 50 else 4 if pct >= 25 else 5
    return severity, f"supplier liability capped at {pct:g}% of annual fees", True


def _payment_terms(c: dict) -> tuple[int, str, bool]:
    advance, net = _num(c, "advance_percent", 0), _num(c, "net_days")
    late = _num(c, "late_interest_percent_per_month", 0)
    if advance:
        severity, found = (5 if advance >= 100 else 4 if advance >= 50 else 3), f"{advance:g}% advance payment"
    elif net is not None:
        severity, found = (1 if net >= 30 else 3 if net >= 15 else 4), f"Net {net:g}"
    else:
        return 3, "no payment terms stated", False
    if late >= 2:
        severity, found = _cap(severity + 1), f"{found}; late interest {late:g}%/month"
    return severity, found, True


def _termination(c: dict) -> tuple[int, str, bool]:
    if not _flag(c, "convenience"):
        return 4, "buyer cannot terminate for convenience", False
    notice = _num(c, "notice_days")
    lock, fee = _num(c, "lock_in_months", 0), _num(c, "early_fee_percent", 0)
    severity = 2 if notice is None else 1 if notice <= 60 else 2 if notice <= 90 else 3
    found = "buyer may exit; notice period not stated" if notice is None else f"buyer may exit on {notice:g} days' notice"
    if lock > 12:
        severity, found = severity + 1, f"{found}; {lock:g}-month minimum commitment"
    if fee > 0:
        severity, found = severity + (2 if fee >= 25 else 1), f"{found}; {fee:g}% early-termination charge"
    return _cap(severity), found, True


_SCORERS = dict(zip(CLAUSES, (_auto_renewal, _liability_cap, _payment_terms, _termination)))


def _check_quote(where: str, quote, contract_norm: str, required: bool) -> str:
    quote = quote or ""
    if not isinstance(quote, str):
        raise ValueError(f"{where}: quote must be text")
    if not quote.strip():
        if required:
            raise ValueError(f"{where}: a verbatim quote from the contract is required")
        return ""
    if len(quote.strip()) < MIN_QUOTE_CHARS:
        raise ValueError(f"{where}: quote is too short to verify; copy the full sentence")
    if _norm(quote) not in contract_norm:
        raise ValueError(f"{where}: quote was not found in the contract. Copy it exactly, without ellipses.")
    return quote.strip()


def assess(facts: dict, contract_text: str) -> dict:
    if not isinstance(facts, dict):
        raise ValueError("facts must be a JSON object")
    contract_norm = _norm(contract_text)
    if not contract_norm:
        raise ValueError("Contract text is empty (a scanned PDF needs OCR first).")
    clauses = {}
    for name in CLAUSES:
        clause = facts.get(name)
        if not isinstance(clause, dict):
            raise ValueError(f"facts must include an object for {name}")
        try:
            severity, found, quote_required = _SCORERS[name](clause)
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from None
        clauses[name] = {"severity": severity, "found": found,
                         "quote": _check_quote(name, clause.get("quote"), contract_norm, quote_required)}

    other = []
    for i, risk in enumerate(facts.get("other_risks") or [], start=1):
        if not isinstance(risk, dict) or not risk.get("risk"):
            raise ValueError(f"other_risks[{i}] needs a 'risk' and a 'quote'")
        other.append({"risk": str(risk["risk"]),
                      "quote": _check_quote(f"other_risks[{i}]", risk.get("quote"), contract_norm, True)})

    severities = [c["severity"] for c in clauses.values()]
    baseline = _cap(math.floor(0.5 * max(severities) + 0.5 * sum(severities) / 4 + 0.5))
    adjustment, reason = facts.get("adjustment", 0), str(facts.get("adjustment_reason") or "").strip()
    if type(adjustment) is not int or adjustment not in (-1, 0, 1):
        raise ValueError("adjustment must be -1, 0 or 1")
    if adjustment and not reason:
        raise ValueError("a non-zero adjustment needs an adjustment_reason")
    return {"risk_score": _cap(baseline + adjustment), "baseline_score": baseline, "adjustment": adjustment,
            "adjustment_reason": reason, "clauses": clauses, "other_risks": other}

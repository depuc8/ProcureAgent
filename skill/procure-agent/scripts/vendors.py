"""Vendor CSV loading, filtering and ranking.

score = .40 price + .30 rating + .20 delivery + .05 preferred + .05 contract on file
"""

from __future__ import annotations

import csv
import difflib
import math
from pathlib import Path

REQUIRED = ("vendor_id", "name", "category", "unit_price", "delivery_days")
CONSTRAINTS = ("price", "delivery", "rating", "certifications", "min_order_qty")
W_PRICE, W_RATING, W_DELIVERY, BONUS_PREFERRED, BONUS_CONTRACT = 0.40, 0.30, 0.20, 0.05, 0.05
_TRUE, _FALSE = {"true", "yes", "y", "1"}, {"false", "no", "n", "0", ""}


def _row(raw: dict) -> dict:
    row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if not isinstance(v, list)}
    missing = [c for c in REQUIRED if not row.get(c)]
    if missing:
        raise ValueError(f"missing {', '.join(missing)}")
    preferred = row.get("is_preferred", "").lower()
    if preferred not in _TRUE | _FALSE:
        raise ValueError(f"is_preferred must be true or false, got {preferred!r}")
    v = {
        "vendor_id": row["vendor_id"], "name": row["name"], "category": row["category"],
        "unit_price": float(row["unit_price"].replace(",", "")),
        "rating": float(row["rating"]) if row.get("rating") else None,
        "delivery_days": int(row["delivery_days"]),
        "certifications": [c.strip() for c in row.get("certifications", "").split(";") if c.strip()],
        "min_order_qty": int(row.get("min_order_qty") or 1),
        "is_preferred": preferred in _TRUE,
        "contract_file": row.get("contract_file", ""),
    }
    if not (math.isfinite(v["unit_price"]) and v["unit_price"] > 0) or v["delivery_days"] < 0:
        raise ValueError("unit_price must be positive and delivery_days not negative")
    if v["rating"] is not None and not 0 <= v["rating"] <= 5:
        raise ValueError("rating must be on a 0-5 scale")
    return v


def load_csv(path: str) -> list[dict]:
    vendors, problems, seen = [], [], set()
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        for line, raw in enumerate(csv.DictReader(fh), start=2):
            try:
                v = _row(raw)
                if v["vendor_id"] in seen:
                    raise ValueError(f"duplicate vendor_id {v['vendor_id']}")
            except ValueError as e:
                problems.append(f"row {line}: {e}")
                continue
            seen.add(v["vendor_id"])
            vendors.append(v)
    if problems:
        raise ValueError("Vendor file has problems (ask the user, do not guess values): " + "; ".join(problems))
    if not vendors:
        raise ValueError("Vendor file has no rows.")
    return vendors


def resolve_category(text: str, categories: list[str]) -> str | None:
    t = text.strip().lower()
    if not t:
        return None
    by_lower = {c.lower(): c for c in categories}
    if t in by_lower:
        return by_lower[t]
    for low, c in by_lower.items():
        if t in low or low in t:
            return c
    close = difflib.get_close_matches(t, list(by_lower), n=1, cutoff=0.6)
    return by_lower[close[0]] if close else None


def search(vendors: list[dict], request: dict, relax: set[str]) -> list[dict]:
    need = {c.lower() for c in request["required_certifications"]}

    def ok(v: dict) -> bool:
        return (v["category"].lower() == request["category"].lower()
                and ("price" in relax or v["unit_price"] * request["quantity"] <= request["budget"])
                and ("delivery" in relax or v["delivery_days"] <= request["max_delivery_days"])
                # an unknown rating is kept: the policy step escalates it instead of hiding the vendor
                and ("rating" in relax or v["rating"] is None or v["rating"] >= request["min_rating"])
                and ("certifications" in relax or need <= {c.lower() for c in v["certifications"]})
                and ("min_order_qty" in relax or request["quantity"] >= v["min_order_qty"]))

    return [v for v in vendors if ok(v)]


def rank(candidates: list[dict], request: dict, top: int) -> list[dict]:
    if not candidates:
        return []
    prices = [v["unit_price"] for v in candidates]
    low, high = min(prices), max(prices)
    ratings = [v["rating"] for v in candidates if v["rating"] is not None]
    scored = []
    for v in candidates:
        price_s = 1.0 if high == low else (high - v["unit_price"]) / (high - low)
        rating_s = 0.0 if v["rating"] is None else min(1.0, max(0.0, (v["rating"] - 3.0) / 2.0))
        delivery_s = min(1.0, max(0.0, 1 - v["delivery_days"] / request["max_delivery_days"]))
        score = (W_PRICE * price_s + W_RATING * rating_s + W_DELIVERY * delivery_s
                 + BONUS_PREFERRED * v["is_preferred"] + BONUS_CONTRACT * bool(v["contract_file"]))
        reasons = []
        if v["unit_price"] == low and len(candidates) > 1:
            reasons.append(f"Lowest unit price of {len(candidates)} candidates")
        if v["rating"] is None:
            reasons.append("No rating supplied (scored as 0)")
        elif v["rating"] == max(ratings):
            reasons.append(f"Highest rating ({v['rating']}/5)")
        reasons.append(f"Delivers in {v['delivery_days']} days (requirement: {request['max_delivery_days']})")
        if v["is_preferred"]:
            reasons.append("Preferred vendor")
        reasons.append("Contract on file" if v["contract_file"] else "No contract on file")
        scored.append({**v, "total_price": round(v["unit_price"] * request["quantity"], 2),
                       "score": round(score, 4), "reasons": reasons})
    scored.sort(key=lambda v: (-v["score"], v["unit_price"], v["vendor_id"]))
    return [{"rank": i, **v} for i, v in enumerate(scored[:top], start=1)]

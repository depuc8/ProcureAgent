"""Amount parsing and formatting, so the agent never does lakh/crore arithmetic."""

from __future__ import annotations

import re

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
UNITS = {
    "k": 1_000, "thousand": 1_000,
    "l": 100_000, "lac": 100_000, "lacs": 100_000, "lakh": 100_000, "lakhs": 100_000,
    "m": 1_000_000, "mn": 1_000_000, "million": 1_000_000,
    "cr": 10_000_000, "crore": 10_000_000, "crores": 10_000_000,
}
_NUMBER = r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(thousand|lakhs?|lacs?|crores?|million|cr|mn|k|l|m)?\b"
_AMOUNT = re.compile(r"\s*(?:[₹$€£]|rs\.?|[a-z]{3})?\s*" + _NUMBER + r"\s*", re.IGNORECASE)


def parse(text: str) -> float | None:
    """'₹40L' -> 4000000; '1.5 crore' -> 15000000; '40,00,000' -> 4000000. None if not a single amount."""
    m = _AMOUNT.fullmatch(text or "")
    if not m:
        return None
    return float(m.group(1).replace(",", "")) * UNITS.get((m.group(2) or "").lower(), 1)


def symbol(currency: str) -> str:
    return SYMBOLS.get(currency.upper(), currency.upper() + " ")


def plain(amount: float, currency: str) -> str:
    """Whole amounts without decimals, others to 2 places; Indian digit grouping for INR."""
    amount = round(abs(amount), 2)
    whole, frac = f"{amount:.2f}".split(".")
    if currency.upper() == "INR" and len(whole) > 3:
        head, groups = whole[:-3], [whole[-3:]]
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join(groups)
    else:
        digits = f"{int(whole):,}"
    return symbol(currency) + digits + ("" if frac == "00" else "." + frac)


def fmt(amount: float, currency: str) -> str:
    """plain() plus a lakh/crore short form for INR: '₹40,00,000 (₹40.00 L)'."""
    text = plain(amount, currency)
    if currency.upper() == "INR" and amount >= 100_000:
        text += f" (₹{amount / 1e7:.2f} Cr)" if amount >= 1e7 else f" (₹{amount / 1e5:.2f} L)"
    return text


def find_amounts(text: str, currency: str) -> list[float]:
    """Every amount in the text that carries this currency's symbol or code."""
    marks = {re.escape(symbol(currency).strip()), re.escape(currency.upper())}
    if currency.upper() == "INR":
        marks.add(r"\bRs\.?")
    pattern = re.compile("(?:" + "|".join(sorted(marks)) + r")\s*" + _NUMBER, re.IGNORECASE)
    return [float(m.group(1).replace(",", "")) * UNITS.get((m.group(2) or "").lower(), 1)
            for m in pattern.finditer(text)]

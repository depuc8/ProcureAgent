# Contract review

Extract the facts from the contract and quote the wording that proves each one. The severity follows from the facts. 1 is safe, 5 is very risky, always from the buyer's side.

## Facts file

```json
{
  "auto_renewal": {
    "present": true, "term_months": 12, "notice_days": 60,
    "quote": "This Agreement shall automatically renew for successive renewal terms of 12 months each"
  },
  "liability_cap": {
    "type": "capped", "percent_of_annual_fees": 100,
    "quote": "aggregate liability under this Agreement is limited to 100% of the fees paid"
  },
  "payment_terms": {
    "advance_percent": 0, "net_days": 45, "late_interest_percent_per_month": 1,
    "quote": "The Buyer shall pay each undisputed invoice within 45 days of receipt"
  },
  "termination": {
    "convenience": true, "notice_days": 30, "lock_in_months": 0, "early_fee_percent": 0,
    "quote": "The Buyer may terminate this Agreement for convenience by giving 30 days' written notice"
  },
  "other_risks": [],
  "adjustment": 0,
  "adjustment_reason": ""
}
```

- All four clauses are required. Use `null` for a number the contract does not state.
- Copy quotes word for word: at least 20 characters, one continuous passage, no ellipses. Line breaks, letter case and curly quotes do not matter.
- A quote may be left empty only when the clause is absent: no auto-renewal, no liability clause, no payment terms, or no termination for convenience. If the contract explicitly excludes something, quote the exclusion.
- `liability_cap.type` is `capped`, `uncapped` or `absent`, and refers to the **supplier's** liability. Convert caps to a percentage of 12 months' fees: "fees paid in the prior 6 months" is 50. If a fixed sum cannot be converted, use `null`.
- `termination.convenience` is about the **buyer's** right to leave without cause. If only the supplier has it, enter `false` and list that under `other_risks`.
- Convert annual late interest to monthly: 18% a year is 1.5.
- Check amendments, schedules and definitions. They often change the main clause.

## Severity

| Clause | Rule |
|---|---|
| Auto-renewal | None: 1. Present: 2, plus 1 if the term is over 12 months, plus 1 if it is 36 months or more, plus 1 if notice is over 60 days, plus 1 if over 120 days. Term or notice not stated: 3. |
| Liability cap | Uncapped: 1. 150% or more: 1. 100% to under 150%: 2. 50% to under 100%: 3. 25% to under 50%: 4. Under 25%: 5. No clause, or not convertible: 3. |
| Payment terms | Advance of 100%: 5; 50% or more: 4; any other advance: 3. Without an advance, Net 30 or longer: 1; Net 15 to 29: 3; shorter: 4. Not stated: 3. Add 1 if late interest is 2% a month or more. |
| Termination | Convenience exit with notice up to 60 days: 1; up to 90: 2; longer: 3; not stated: 2. Add 1 for a lock-in over 12 months. Add 1 for an early exit fee, or 2 if the fee is 25% or more. No convenience exit: 4. |

Each severity is capped at 5.

```
baseline = round half up (0.5 × worst severity + 0.5 × average severity)
score    = baseline + adjustment, kept between 1 and 5
```

## Other risks and adjustment

Look for risks the four clauses do not cover, and list each as `{"risk": "...", "quote": "..."}`:

- exclusivity or minimum purchase commitments
- supplier's right to change prices alone
- assignment without the buyer's consent
- one-sided indemnities
- weak warranty, or no remedy for late delivery
- data protection gaps where the supplier handles personal data
- governing law or courts far from the buyer

`adjustment` may be -1, 0 or 1, and needs a reason if it is not 0. Use 1 when these risks make the contract clearly worse than the four clauses suggest. Use -1 only when something in the contract offsets a flagged clause.

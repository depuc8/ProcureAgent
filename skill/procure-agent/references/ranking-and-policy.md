# Ranking and policy rules

`scripts/vendors.py` and `scripts/policy.py` implement these rules. Use this page to explain a result, or to work by hand when the scripts cannot run.

## Who qualifies

A vendor qualifies if the category matches and all of these hold:

- unit price × quantity is within the budget
- delivery is within the deadline
- the rating is at least the policy minimum, or is blank
- it holds every required certification
- the quantity meets its minimum order

First consider only vendors with a contract on file. If fewer than 3 of them qualify, consider all vendors and say so.

## Ranking

Score each qualifying vendor and keep the top 3. Ties go to the lower price.

```
score = 0.40 × price + 0.30 × rating + 0.20 × delivery
        + 0.05 if preferred + 0.05 if a contract is on file

price    = (highest price − this price) / (highest price − lowest price); 1 if all are equal
rating   = (rating − 3) / 2, kept between 0 and 1; 0 if blank
delivery = 1 − delivery days / deadline days, kept between 0 and 1
```

Highest and lowest price are taken over all qualifying vendors, not just the top 3.

## Policy decision

Take the numbers from the policy file.

**Reject** if any of these is true:

- the total is over the budget, the single-PO limit or the highest approval tier
- the rating is below the minimum
- delivery is later than the deadline
- a required certification is missing
- the quantity is below the vendor's minimum order
- the contract score is at or above the rejection score

**Otherwise collect approvers:**

| Condition | Approver |
|---|---|
| The tier for the total has an approver | That approver |
| The rating is blank | Procurement role |
| Non-preferred, and the total is above the non-preferred threshold | Procurement role |
| Non-preferred, and a shortlisted preferred vendor's unit price is at most (1 + tolerance) × this price | Procurement role |
| No contract on file, if the policy requires one | Legal role |
| The contract score is at or above the legal threshold | Legal role |

With any approver the decision is **needs approval**; with none it is **approve**. A contract score at the advisory level adds a note but no approver.

## Draft check

Before showing the recommendation, confirm that it:

- states the budget, the recommended vendor's total, its contract score as `N/5` (or "no contract on file"), and every required approver
- names every shortlisted vendor
- mentions any relaxed constraint, and the example policy if one was used
- contains no amount that is missing from the inputs or cannot be derived from them

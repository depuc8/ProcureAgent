# Recommendation template

Keep it to about one page. Take every figure from the script output.

```markdown
# Purchase recommendation: {quantity} × {category}

**Recommendation:** Buy from {vendor} for {total}, against a budget of {budget}.
**Approval outcome:** {approve | needs approval from: ...}
**Contract risk:** {N}/5 {or: no contract on file}

## Why this vendor
{2 to 4 sentences. If a cheaper vendor was passed over, say why.}

## Options compared
| Vendor | Unit price | Total | Rating | Delivery | Contract risk | Policy outcome |
|---|---|---|---|---|---|---|
{one row for every shortlisted vendor, including rejected ones with the reason}

## Contract points to act on
{For the recommended vendor: each clause with severity 3 or more, and each other risk, with its quote and the change to ask for. Leave out if there are none.}

## Conditions before raising a PO
{conditions from the policy decision}

## Basis
Request: {quantity, category, budget, deadline, certifications}. Policy version: {version}.
{If they apply: constraints relaxed; example policy used; figures worked out by hand.}
```

If no vendor is recommended, replace the first block with **Recommendation: no vendor**, give the reason each option was rejected, and list what would have to change (budget, deadline or contract terms).

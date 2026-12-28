# Input formats

## Vendor CSV

One row per vendor offer. See `assets/sample/vendors.csv`.

| Column | Required | Notes |
|---|---|---|
| `vendor_id` | yes | Any unique id. Make up `V1`, `V2`... if the user has none. |
| `name` | yes | |
| `category` | yes | Use the same wording for comparable offers. |
| `unit_price` | yes | A number in the policy currency, without a symbol. |
| `delivery_days` | yes | Calendar days. 1 week = 7. |
| `rating` | no | 0 to 5. Blank scores 0 in the ranking and adds an approver. Convert other scales and tell the user. |
| `certifications` | no | Separated by `;`, for example `ISO 9001;BIS` |
| `min_order_qty` | no | Defaults to 1. |
| `is_preferred` | no | `true` or `false`. Blank means false. |
| `contract_file` | no | Path relative to the CSV. Blank means no contract on file. |

When building the CSV from quotes, show it to the user for confirmation before ranking.

## Policy JSON

Copy an example from `assets/` and edit it. Set `is_example` to `false` once the user has confirmed the rules are theirs.

| Field | Meaning |
|---|---|
| `currency` | ISO code. All amounts in the file use it. |
| `approval_tiers` | Ascending. The first tier with `up_to` at or above the total applies. `approver: null` means automatic approval. |
| `hard_limits.max_single_po` | Orders above this are rejected. |
| `hard_limits.min_vendor_rating` | Vendors rated below this are rejected. |
| `hard_limits.reject_contract_risk_at_or_above` | Contract score that causes rejection. |
| `vendor_rules.non_preferred_escalates_above` | Orders above this from a non-preferred vendor go to the procurement role. |
| `vendor_rules.preferred_price_tolerance_pct` | A non-preferred vendor also escalates if a shortlisted preferred vendor costs no more than this percentage above it. |
| `vendor_rules.contract_risk_requires_legal_at_or_above` | Contract score that adds the legal role. |
| `vendor_rules.contract_risk_advisory_at` | Contract score that adds an advisory note. |
| `vendor_rules.missing_contract_requires_legal` | Whether a vendor without a contract needs the legal role. |
| `escalation_roles` | Titles of the procurement and legal approvers. |

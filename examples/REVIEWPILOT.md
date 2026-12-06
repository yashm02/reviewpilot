# Notes for ReviewPilot

Put a file like this at the root of your repository (as `REVIEWPILOT.md`). ReviewPilot
reads it before every review and audit, so the reviewer knows what the project is for and
what matters most. For pull requests it reads the copy on the **base** branch, so a pull
request cannot change the rules it is reviewed against.

## What this project is

An online store for handmade jewellery. Customers browse, sign up, pay with Razorpay and
track orders. Two staff members use the admin pages to manage stock and refunds.

## What matters most

- Checkout and payment verification: a bug here loses money.
- Customer addresses and phone numbers are personal data: they must never appear in logs,
  error messages or URLs.
- Admin pages must check the staff role on the server, not only hide buttons.

## Conventions

- Prices are integers in paise. Any floating-point money maths is a bug.
- All database access goes through `src/db/` with parameterised queries.
- We support the last two versions of Chrome, Safari and Firefox, and phones from 360 px wide.

## Please ignore

- `scripts/seed-demo-data.js`: local demo data only, never deployed.

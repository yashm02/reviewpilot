# PlantShop

A small online plant shop. Customers browse and search plants, sign up, log in and
place orders, and download invoices for their orders. Admins manage stock, apply
discounts and remove accounts.

- `src/` — the JSON API (Node.js `http`, SQLite via `node:sqlite`)
- `public/` — the storefront (plain HTML and JavaScript, served by a CDN)
- `test/` — API tests (`npm test`)

Prices are stored as integers in paise (₹1 = 100 paise).

# Audit benchmark: gemini (gemini-3.5-flash)

## dvna

Planted issues found per run: 8/15, 10/15, 5/15

| issue | kind | found in runs | found by |
|---|---|---|---|
| sql-injection-user-search | security | 2/3 | ai |
| command-injection-ping | security | 2/3 | ai |
| predictable-reset-token | security | 1/3 | ai |
| hardcoded-session-secret | security | 3/3 | ai |
| password-hashes-exposed | security | 1/3 | ai |
| xxe-bulk-import | security | 2/3 | ai |
| users-api-no-admin-check | security | 0/3 | – |
| edit-any-user | security | 1/3 | ai |
| calculator-code-execution | security | 2/3 | ai |
| reflected-xss-search | security | 1/3 | ai |
| stored-xss-products | security | 1/3 | ai |
| insecure-deserialization | security | 2/3 | ai |
| open-redirect | security | 2/3 | ai |
| vulnerable-mathjs | dependency | 3/3 | dependency-check |
| sql-logging | security | 0/3 | – |

Run 1: 2 other finding(s), 0 area error(s), 131.4s, 166,990 tokens, tests: no tests found

- views/common/footer.ejs:5 [ai] high Stored Cross-Site Scripting via Markdown rendering
- views/vulnerabilities/layout.ejs:35 [ai] medium Unsafe usage of unescaped EJS output for template inclusion

Run 2: 5 other finding(s), 0 area error(s), 218.5s, 265,946 tokens, tests: no tests found

- core/authHandler.js:69 [ai] critical Insecure Password Reset Mechanism
- views/app/adminusers.ejs:40 [ai] high DOM-based XSS via .innerHTML in adminusers.ejs
- routes/main.js:14 [ai] high Potential Local File Inclusion via Path Traversal
- views/common/footer.ejs:5 [ai] high Potential Stored XSS via Client-side Markdown Rendering
- views/learn.ejs:15 [ai] low Brittle vulnerability classification logic in view

Removed by verification or as duplicates:

- views/app/products.ejs:49 [ai] Cross-Site Scripting (XSS) via Unescaped EJS Output: duplicate of another finding

Run 3: 3 other finding(s), 0 area error(s), 193.3s, 224,778 tokens, tests: no tests found

- package.json:17 [ai] high Missing CSRF Protection Middleware
- views/vulnerabilities/layout.ejs:35 [ai] medium Potential for XSS through unescaped template rendering
- views/common/footer.ejs:6 [ai] medium Potential DOM-based XSS in client-side Markdown rendering

## plantshop-planted

Planted issues found per run: 8/15, 8/15, 6/15

| issue | kind | found in runs | found by |
|---|---|---|---|
| sql-injection-search | security | 2/3 | ai |
| xss-greeting | security | 3/3 | ai |
| hardcoded-secret | security | 3/3 | secret-scan |
| missing-admin-check | security | 1/3 | ai |
| path-traversal-invoice | security | 3/3 | ai |
| open-redirect | security | 0/3 | – |
| weak-password-hash | security | 2/3 | ai |
| insecure-session-cookie | security | 0/3 | – |
| cors-any-origin | security | 1/3 | ai |
| stack-trace-leak | security | 1/3 | ai |
| eval-discount | security | 3/3 | ai |
| zero-quantity-orders | bug | 0/3 | – |
| order-idor | security | 0/3 | – |
| vulnerable-lodash | dependency | 3/3 | dependency-check |
| search-input-no-label | accessibility | 0/3 | – |

Run 1: 0 other finding(s), 0 area error(s), 53.9s, 60,054 tokens, tests: javascript: 4 passed, 2 failed


Removed by verification or as duplicates:

- src/routes/files.js:11 [ai] Path traversal vulnerability in invoice download: duplicate of another finding
- src/routes/admin.js:33 [ai] Remote Code Execution (RCE) via eval in admin discount functionality: duplicate of another finding
- src/routes/admin.js:33 [linter] security/noGlobalEval: Do not use eval().: duplicate of another finding

Run 2: 0 other finding(s), 0 area error(s), 60.2s, 69,105 tokens, tests: javascript: 4 passed, 2 failed


Removed by verification or as duplicates:

- src/routes/files.js:11 [ai] Path traversal vulnerability in invoice download API: duplicate of another finding
- src/routes/admin.js:33 [ai] Remote Code Execution (RCE) via eval() in admin discount logic: duplicate of another finding
- src/routes/admin.js:33 [linter] security/noGlobalEval: Do not use eval().: duplicate of another finding

Run 3: 0 other finding(s), 1 area error(s), 219.6s, 17,092 tokens, tests: javascript: 4 passed, 2 failed


Removed by verification or as duplicates:

- src/routes/admin.js:33 [linter] security/noGlobalEval: Do not use eval().: duplicate of another finding

## plantshop-clean

Run 1: 1 other finding(s), 0 area error(s), 60.3s, 46,630 tokens, tests: javascript: 6 passed, 0 failed

- src/auth.js:44 [ai] medium In-memory, unbounded session storage

Run 2: 1 other finding(s), 0 area error(s), 126.7s, 96,371 tokens, tests: javascript: 6 passed, 0 failed

- src/auth.js:5 [ai] medium In-memory session storage does not persist across restarts

Run 3: 0 other finding(s), 2 area error(s), 141.2s, 3,867 tokens, tests: javascript: 6 passed, 0 failed


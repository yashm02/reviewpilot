# Audit benchmark: static (checks only)

## dvna

Planted issues found per run: 1/15

| issue | kind | found in runs | found by |
|---|---|---|---|
| sql-injection-user-search | security | 0/1 | – |
| command-injection-ping | security | 0/1 | – |
| predictable-reset-token | security | 0/1 | – |
| hardcoded-session-secret | security | 0/1 | – |
| password-hashes-exposed | security | 0/1 | – |
| xxe-bulk-import | security | 0/1 | – |
| users-api-no-admin-check | security | 0/1 | – |
| edit-any-user | security | 0/1 | – |
| calculator-code-execution | security | 0/1 | – |
| reflected-xss-search | security | 0/1 | – |
| stored-xss-products | security | 0/1 | – |
| insecure-deserialization | security | 0/1 | – |
| open-redirect | security | 0/1 | – |
| vulnerable-mathjs | dependency | 1/1 | dependency-check |
| sql-logging | security | 0/1 | – |

Run 1: 0 other finding(s), 0 area error(s), 3.3s, 0 tokens, tests: no tests found


## plantshop-planted

Planted issues found per run: 3/15

| issue | kind | found in runs | found by |
|---|---|---|---|
| sql-injection-search | security | 0/1 | – |
| xss-greeting | security | 0/1 | – |
| hardcoded-secret | security | 1/1 | secret-scan |
| missing-admin-check | security | 0/1 | – |
| path-traversal-invoice | security | 0/1 | – |
| open-redirect | security | 0/1 | – |
| weak-password-hash | security | 0/1 | – |
| insecure-session-cookie | security | 0/1 | – |
| cors-any-origin | security | 0/1 | – |
| stack-trace-leak | security | 0/1 | – |
| eval-discount | security | 1/1 | linter |
| zero-quantity-orders | bug | 0/1 | – |
| order-idor | security | 0/1 | – |
| vulnerable-lodash | dependency | 1/1 | dependency-check |
| search-input-no-label | accessibility | 0/1 | – |

Run 1: 0 other finding(s), 0 area error(s), 7.0s, 0 tokens, tests: javascript: 4 passed, 2 failed


## plantshop-clean

Run 1: 0 other finding(s), 0 area error(s), 1.8s, 0 tokens, tests: javascript: 6 passed, 0 failed


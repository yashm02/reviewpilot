# Benchmark: static (linters+tests)

| metric | value |
|---|---|
| runs | 1 |
| recall_per_run | [0.4] |
| bug_cases | 20 |
| recall | 0.4 |
| clean_cases | 6 |
| false_alarm_rate | 0.0 |
| extra_findings | 0 |
| errors | 0 |
| median_turns | 0.0 |
| median_tool_calls | 0.0 |
| median_seconds | 0.9 |
| total_tokens | 0 |

| case | found in runs |
|---|---|
| off-by-one-pagination | 1/1 |
| float-discount | 0/1 |
| sql-injection | 1/1 |
| mutable-default | 1/1 |
| validation-removed | 0/1 |
| swallowed-exception | 1/1 |
| file-handle-leak | 0/1 |
| boundary-operator | 1/1 |
| negative-quantity | 0/1 |
| eval-input | 1/1 |
| hardcoded-secret | 0/1 |
| divide-by-zero | 0/1 |
| case-mismatch | 1/1 |
| overwrite-on-save | 0/1 |
| clean-docstrings (clean) | no false alarm in 1/1 |
| clean-rename (clean) | no false alarm in 1/1 |
| clean-new-test (clean) | no false alarm in 1/1 |
| clean-format-price (clean) | no false alarm in 1/1 |
| js-xss-greeting | 0/1 |
| js-missing-admin-check | 0/1 |
| js-sqli-category | 0/1 |
| js-open-redirect | 0/1 |
| js-idor-order | 0/1 |
| js-stock-not-decremented | 1/1 |
| js-clean-rename (clean) | no false alarm in 1/1 |
| js-clean-healthcheck (clean) | no false alarm in 1/1 |

| run | case | result | status | turns | tool calls | findings |
|---|---|---|---|---|---|---|
| 1 | off-by-one-pagination | found ✓ | completed | 0 | 0 | 1 |
| 1 | float-discount | missed | completed | 0 | 0 | 0 |
| 1 | sql-injection | found ✓ | completed | 0 | 0 | 2 |
| 1 | mutable-default | found ✓ | completed | 0 | 0 | 1 |
| 1 | validation-removed | missed | completed | 0 | 0 | 0 |
| 1 | swallowed-exception | found ✓ | completed | 0 | 0 | 1 |
| 1 | file-handle-leak | missed | completed | 0 | 0 | 0 |
| 1 | boundary-operator | found ✓ | completed | 0 | 0 | 1 |
| 1 | negative-quantity | missed | completed | 0 | 0 | 0 |
| 1 | eval-input | found ✓ | completed | 0 | 0 | 1 |
| 1 | hardcoded-secret | missed | completed | 0 | 0 | 0 |
| 1 | divide-by-zero | missed | completed | 0 | 0 | 0 |
| 1 | case-mismatch | found ✓ | completed | 0 | 0 | 1 |
| 1 | overwrite-on-save | missed | completed | 0 | 0 | 0 |
| 1 | clean-docstrings | clean ✓ | completed | 0 | 0 | 0 |
| 1 | clean-rename | clean ✓ | completed | 0 | 0 | 0 |
| 1 | clean-new-test | clean ✓ | completed | 0 | 0 | 0 |
| 1 | clean-format-price | clean ✓ | completed | 0 | 0 | 0 |
| 1 | js-xss-greeting | missed | completed | 0 | 0 | 0 |
| 1 | js-missing-admin-check | missed | completed | 0 | 0 | 0 |
| 1 | js-sqli-category | missed | completed | 0 | 0 | 0 |
| 1 | js-open-redirect | missed | completed | 0 | 0 | 0 |
| 1 | js-idor-order | missed | completed | 0 | 0 | 0 |
| 1 | js-stock-not-decremented | found ✓ | completed | 0 | 0 | 1 |
| 1 | js-clean-rename | clean ✓ | completed | 0 | 0 | 0 |
| 1 | js-clean-healthcheck | clean ✓ | completed | 0 | 0 | 0 |

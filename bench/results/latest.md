# Benchmark: gemini (gemini-3.1-flash-lite)

| metric | value |
|---|---|
| runs | 3 |
| recall_per_run | [0.857, 0.857, 0.429] |
| bug_cases | 42 |
| recall | 0.714 |
| clean_cases | 12 |
| false_alarm_rate | 0.0 |
| extra_findings | 0 |
| errors | 14 |
| median_turns | 6.0 |
| median_tool_calls | 5.0 |
| median_seconds | 33.15 |
| total_tokens | 524031 |

| case | found in runs |
|---|---|
| off-by-one-pagination | 3/3 |
| float-discount | 3/3 |
| sql-injection | 3/3 |
| mutable-default | 3/3 |
| validation-removed | 1/3 |
| swallowed-exception | 3/3 |
| file-handle-leak | 2/3 |
| boundary-operator | 2/3 |
| negative-quantity | 2/3 |
| eval-input | 2/3 |
| hardcoded-secret | 2/3 |
| divide-by-zero | 2/3 |
| case-mismatch | 0/3 |
| overwrite-on-save | 2/3 |
| clean-docstrings (clean) | no false alarm in 3/3 |
| clean-rename (clean) | no false alarm in 3/3 |
| clean-new-test (clean) | no false alarm in 3/3 |
| clean-format-price (clean) | no false alarm in 3/3 |

| run | case | result | status | turns | tool calls | findings |
|---|---|---|---|---|---|---|
| 1 | off-by-one-pagination | found ✓ | completed | 4 | 3 | 1 |
| 1 | float-discount | found ✓ | completed | 13 | 12 | 1 |
| 1 | sql-injection | found ✓ | completed | 5 | 4 | 1 |
| 1 | mutable-default | found ✓ | completed | 7 | 6 | 1 |
| 1 | validation-removed | missed | error | 3 | 3 | 0 |
| 1 | swallowed-exception | found ✓ | completed | 7 | 6 | 1 |
| 1 | file-handle-leak | found ✓ | completed | 5 | 4 | 1 |
| 1 | boundary-operator | found ✓ | completed | 7 | 6 | 1 |
| 1 | negative-quantity | found ✓ | completed | 9 | 8 | 1 |
| 1 | eval-input | found ✓ | completed | 7 | 6 | 1 |
| 1 | hardcoded-secret | found ✓ | completed | 6 | 5 | 1 |
| 1 | divide-by-zero | found ✓ | completed | 7 | 6 | 1 |
| 1 | case-mismatch | missed | error | 3 | 3 | 0 |
| 1 | overwrite-on-save | found ✓ | completed | 6 | 5 | 1 |
| 1 | clean-docstrings | clean ✓ | completed | 6 | 5 | 0 |
| 1 | clean-rename | clean ✓ | completed | 6 | 5 | 0 |
| 1 | clean-new-test | clean ✓ | completed | 6 | 5 | 0 |
| 1 | clean-format-price | clean ✓ | completed | 4 | 3 | 0 |
| 2 | off-by-one-pagination | found ✓ | completed | 4 | 3 | 1 |
| 2 | float-discount | found ✓ | completed | 11 | 10 | 1 |
| 2 | sql-injection | found ✓ | completed | 6 | 5 | 1 |
| 2 | mutable-default | found ✓ | completed | 7 | 6 | 1 |
| 2 | validation-removed | missed | completed | 7 | 6 | 0 |
| 2 | swallowed-exception | found ✓ | completed | 7 | 6 | 1 |
| 2 | file-handle-leak | found ✓ | completed | 5 | 4 | 1 |
| 2 | boundary-operator | found ✓ | completed | 5 | 4 | 1 |
| 2 | negative-quantity | found ✓ | completed | 13 | 12 | 1 |
| 2 | eval-input | found ✓ | completed | 7 | 6 | 1 |
| 2 | hardcoded-secret | found ✓ | completed | 4 | 3 | 1 |
| 2 | divide-by-zero | found ✓ | completed | 9 | 8 | 1 |
| 2 | case-mismatch | missed | completed | 8 | 7 | 0 |
| 2 | overwrite-on-save | found ✓ | completed | 12 | 11 | 1 |
| 2 | clean-docstrings | clean ✓ | completed | 5 | 4 | 0 |
| 2 | clean-rename | clean ✓ | completed | 6 | 5 | 0 |
| 2 | clean-new-test | clean ✓ | completed | 6 | 5 | 0 |
| 2 | clean-format-price | clean ✓ | completed | 4 | 3 | 0 |
| 3 | off-by-one-pagination | found ✓ | completed | 4 | 3 | 1 |
| 3 | float-discount | found ✓ | completed | 13 | 12 | 1 |
| 3 | sql-injection | found ✓ | completed | 7 | 6 | 1 |
| 3 | mutable-default | found ✓ | completed | 7 | 6 | 1 |
| 3 | validation-removed | found ✓ | completed | 6 | 5 | 1 |
| 3 | swallowed-exception | found ✓ | completed | 7 | 6 | 1 |
| 3 | file-handle-leak | missed | error | 5 | 5 | 0 |
| 3 | boundary-operator | missed | error | 1 | 1 | 0 |
| 3 | negative-quantity | missed | error | 0 | 0 | 0 |
| 3 | eval-input | missed | error | 0 | 0 | 0 |
| 3 | hardcoded-secret | missed | error | 0 | 0 | 0 |
| 3 | divide-by-zero | missed | error | 0 | 0 | 0 |
| 3 | case-mismatch | missed | error | 0 | 0 | 0 |
| 3 | overwrite-on-save | missed | error | 0 | 0 | 0 |
| 3 | clean-docstrings | clean ✓ | error | 1 | 1 | 0 |
| 3 | clean-rename | clean ✓ | error | 0 | 0 | 0 |
| 3 | clean-new-test | clean ✓ | error | 0 | 0 | 0 |
| 3 | clean-format-price | clean ✓ | error | 0 | 0 | 0 |

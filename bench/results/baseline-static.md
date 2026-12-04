# Benchmark: static (ruff+pytest)

| metric | value |
|---|---|
| bug_cases | 14 |
| recall | 0.5 |
| clean_cases | 4 |
| false_alarm_rate | 0.5 |
| extra_findings | 1 |
| errors | 0 |
| median_turns | 0.0 |
| median_tool_calls | 0.0 |
| median_seconds | 0.5 |
| total_tokens | 0 |

| case | result | status | turns | tool calls | findings |
|---|---|---|---|---|---|
| off-by-one-pagination | found ✓ | completed | 0 | 0 | 1 |
| float-discount | missed | completed | 0 | 0 | 0 |
| sql-injection | found ✓ | completed | 0 | 0 | 2 |
| mutable-default | found ✓ | completed | 0 | 0 | 1 |
| validation-removed | missed | completed | 0 | 0 | 1 |
| swallowed-exception | found ✓ | completed | 0 | 0 | 1 |
| file-handle-leak | missed | completed | 0 | 0 | 0 |
| boundary-operator | found ✓ | completed | 0 | 0 | 1 |
| negative-quantity | missed | completed | 0 | 0 | 0 |
| eval-input | found ✓ | completed | 0 | 0 | 1 |
| hardcoded-secret | missed | completed | 0 | 0 | 0 |
| divide-by-zero | missed | completed | 0 | 0 | 0 |
| case-mismatch | found ✓ | completed | 0 | 0 | 1 |
| overwrite-on-save | missed | completed | 0 | 0 | 0 |
| clean-docstrings | clean ✓ | completed | 0 | 0 | 0 |
| clean-rename | clean ✓ | completed | 0 | 0 | 0 |
| clean-new-test | false alarm | completed | 0 | 0 | 1 |
| clean-format-price | false alarm | completed | 0 | 0 | 1 |

# Benchmark: static (ruff+pytest)

| metric | value |
|---|---|
| runs | 2 |
| recall_per_run | [1.0, 1.0] |
| bug_cases | 2 |
| recall | 1.0 |
| clean_cases | 2 |
| false_alarm_rate | 0.0 |
| extra_findings | 0 |
| errors | 0 |
| median_turns | 0.0 |
| median_tool_calls | 0.0 |
| median_seconds | 0.9 |
| total_tokens | 0 |

| case | found in runs |
|---|---|
| sql-injection | 2/2 |
| clean-rename (clean) | no false alarm in 2/2 |

| run | case | result | status | turns | tool calls | findings |
|---|---|---|---|---|---|---|
| 1 | sql-injection | found ✓ | completed | 0 | 0 | 2 |
| 1 | clean-rename | clean ✓ | completed | 0 | 0 | 0 |
| 2 | sql-injection | found ✓ | completed | 0 | 0 | 2 |
| 2 | clean-rename | clean ✓ | completed | 0 | 0 | 0 |

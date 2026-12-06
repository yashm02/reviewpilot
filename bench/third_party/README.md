# Third-party benchmark code

Held-out test projects that ReviewPilot's author did not write, so the audit is
measured on vulnerabilities chosen by someone else.

| Folder | Project | Source | Licence |
|---|---|---|---|
| `dvna/` | Damn Vulnerable NodeJS Application, by Appsecco | github.com/appsecco/dvna at commit `9ba473add536f66ac9007966acb2a775dd31277a` | MIT (see `dvna/LICENSE`) |

Only the application code is copied (no `public/` assets, no docs). The expected
vulnerabilities in `bench/audit/dvna.yaml` come from DVNA's own solution guide
(`docs/solution/` in its repository).

**This code is deliberately insecure. Never run or deploy it.**

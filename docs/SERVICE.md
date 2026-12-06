# Running ReviewPilot audits as a paid service

A practical playbook for selling **website and app code audits**: what to offer, how to run one, how to protect the client's code, and what to check before a report goes out.

> Not legal or tax advice. Before taking money, check your employment contract for clauses on side work or moonlighting, and ask a CA about registration and GST once you have regular income.

---

## 1. The offer

**"Pre-launch code and security audit"**: a written report, delivered within an agreed time, listing real problems in the client's website or app with exact locations and fixes, **checked by a person**.

| What the client gets | How ReviewPilot produces it |
|---|---|
| Security problems (injection, XSS, broken access control, leaked secrets, insecure cookies/CORS...) | AI review area by area, linters' security rules, secret scan |
| Bugs and broken edge cases | AI review, the project's own tests run in a sandbox |
| Vulnerable libraries | Dependency check against the OSV database |
| Live-site problems (HTTPS, security headers, cookies, SEO and mobile basics) | `--url` site check |
| A plain-language summary of what the project does and where the risk is | The overview step |
| Honest coverage ("we reviewed X of Y files") | Coverage section |

**Who buys:** small businesses launching a site, freelancers and small agencies who build sites for others, startups before a funding round or a big launch.

**Your edge over self-serve tools:** a human checks every finding, removes noise, and explains the result in plain language, with a fixed price and a short turnaround.

## 2. Pricing: how to work it out

Do not copy a number from anywhere, this one included. Work it out:

1. **Cost per audit** = AI tokens × your provider's current price + your hours × your hourly rate. The audit JSON (`--json`) reports tokens used. A small site (15 files, about 600 lines) used about 60–100k tokens in testing; measure your own runs.
2. **Your hours** are mostly verification: about 2–5 minutes per finding, plus writing the summary call or email.
3. **Price by size tier** (for example: up to 2,000 lines / up to 10,000 / larger by quote), with a fixed turnaround.
4. Check what freelancers charge for "website security audit" and "code review" on the platforms your clients use, and position yourself as the fast, human-checked option.
5. Offer a **re-audit after fixes** at a lower price. It's useful to the client and it's repeat business.

## 3. Running an audit, step by step

**Before you start**
- [ ] Written agreement: scope (which repository or folder, which live URL), delivery date, price, confidentiality (an NDA if the client asks), and a sentence confirming **the client owns the code and the site and authorises the review**.
- [ ] Get access the least risky way: a **read-only** GitHub invite, or a zip of the code. Never accept production passwords, `.env` files or database dumps. Ask the client to remove those before sending.
- [ ] Check which AI provider will process the code, and that it is acceptable to the client (see section 4).

**Run it**
```bash
uv run reviewpilot sandbox-build                       # once
uv run reviewpilot audit ./client-project \
    --url https://client-site.example \
    --out audit.md --html audit.html --client "Client name"
# or straight from GitHub (read-only token):
uv run reviewpilot audit --github client-org/site --url https://client-site.example --html audit.html
```
Useful options: `--max-areas 20` for bigger projects (more AI cost), `--no-tests` if the tests need services the sandbox cannot provide (a database, an API).

**Verify (do not skip this)**
- [ ] Open every finding at its file and line. Confirm it's real and that the severity is right.
- [ ] Remove false positives. Lower severities that are overstated. Add anything you noticed yourself.
- [ ] Check the **coverage** section. If areas weren't reviewed, either rerun with a larger `--max-areas` or tell the client plainly which parts weren't covered.
- [ ] Read the **notes** (for example "no package-lock.json: dependencies not checked") and mention them.
- [ ] For each critical or high finding, make sure the fix is clear enough for their developer to act on.

**Deliver**
- [ ] Send `audit.html` (it prints cleanly to PDF from any browser) with a short summary email: the top 3 things to fix first.
- [ ] Offer a 20-minute call to walk through it.
- [ ] **Delete the client's code** from your machine once the report is delivered, and say that you have.

## 4. Protecting the client's code

- **Use a paid API.** On Gemini's free tier, Google may use what you send to improve its products. Client code must never go through it. Use a paid tier (paid Gemini or the Anthropic API) whose terms do not use your requests for training, and check the provider's current data policy before your first client.
- **What leaves your machine:** code snippets go to the AI provider. Package names and versions (not code) go to OSV for the dependency check. The live-site check makes ordinary page requests to the client's site.
- **What stays local:** tests run in a Docker sandbox on your machine, with no network while they run.
- **Secrets:** the report masks secrets it finds (`Xq7r…(24 chars)`). Tell the client to **rotate** any secret found, because it's in their git history too.
- **Retention:** keep the report, delete the code. Don't reuse client code for anything else.

## 5. What to tell clients ReviewPilot does not do

- It is not a penetration test: it reads code and checks the site's responses, it does not attack the running site.
- It does not prove the absence of bugs. It's a strong first pass that is checked by a person.
- Tests that need external services (databases, payment APIs) may not run in the sandbox. The report says so.
- Languages: the checks are strongest for JavaScript/TypeScript and Python. Other languages get the AI review and the secret and dependency checks, but no linter or test run.

## 6. First clients

1. Audit your own projects and two or three open-source sites, and publish an example report with the client's permission, or one for a demo project.
2. Offer 3–5 free or discounted audits to small businesses or freelancers in exchange for feedback and a testimonial.
3. Track for each audit: hours spent, tokens used, how many findings survived your check, and whether the client fixed them. That's your pricing data, and it's also a good interview story.

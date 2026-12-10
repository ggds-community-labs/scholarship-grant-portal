# Scholarship & Grant Portal

Publish verified opportunities, accept basic applications, and issue private tracking receipts.

**Status:** work-in-progress first vertical slice; not ready for live production traffic. Independent open-source project; **not affiliated with or endorsed by the Government of Ghana, GGDS maintainers, or any ministry**. No government coat of arms or official institutional masthead is bundled.

## Design-system policy

Use official GGDS packages rather than a competing component library. Version initially pinned to `@ggds/css@0.5.0`. The project must distinguish its own application bugs from upstream GGDS issues. Do not use or redistribute Nana's private code.

## Performance policy

- Cold first-use lightweight routes target **≤100 KiB** transferred; interactive routes **≤150 KiB**; compressed initial JavaScript **≤40 KiB**. Measure real network loads in PRs.
- Initial routes are HTML-first with no required client JS, and heavy future features must load on demand.
- Real 3G trace, low-end phone testing, accessibility testing, security review and functional verification are release requirements.
- See `docs/performance.md` and `.github/workflows/ci.yml`.

## Roadmap / scope

Current slice does not claim full product maturity. The next tasks include authentication/permissions where appropriate, rate limiting, retention/privacy policy, reliable hosting, testing on real low-end Android phones, and monitoring.

## Run locally

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
# Required to load the genuine GGDS CSS (internet/npm access required):
npm install --ignore-scripts --no-audit --no-fund
npm run ggds:assets
uvicorn app:app --reload --port 8000
```

Open http://127.0.0.1:8000 . For local checks:

```bash
pytest -q
PYTHONPATH=. python tools/perf_budget.py
```

`ggds.min.css` is generated from the official npm package and intentionally not checked in. Without it the HTML still works, but the design system has **not** been visually verified. Real cold-cache network measurements are pending.

Never deploy the current slice as a public live service without authenticating administrators, implementing abuse/rate-limit protection, privacy controls, secure hosting, independent security review, accessibility checks and real device testing.

## Current capability

The operator publishes opportunities through a local trusted CLI and the applicant receives a private tracking link:

```bash
python app.py add 'Sample training scholarship' 'Example Foundation' 'Illustrative opportunity only'
python app.py review 1 under_review
```

The first slice deliberately does not collect real identities or documents. Required before real applications: verified publishers, applicant auth, retention/deletion and secure document storage.

### Official GGDS subsetting

The asset build runs the actual upstream `ggds-css-subset` tool on `app.py` and `core.py`, generating only the GGDS CSS components used. No custom component library is shipped. `static/ggds.min.css` is a generated, ignored file.

## Submission abuse controls (first-slice only)

Public submissions accept **URL-encoded forms only**, enforce a **20,000-byte streamed body limit**, reject duplicate fields and accept at most eight fields. There is a SQLite-backed per-client limit of **10 accepted submissions per hour** with HTTP 429 and Retry-After. Client identifiers are HMAC-hashed rather than storing raw IP addresses.

Set a long, random `APP_RATE_SECRET` consistently across workers. Configure trusted proxy handling server-side; do not trust unverified forwarded-IP headers. A shared database is necessary for consistent limits across instances. These basic protections are not a substitute for authentication, verified organisation roles, spam controls or privacy review; do not treat this as production ready.

## Catalogue and preview journey

The directory compares funding type, study level and deadline. Each listing includes eligibility, requirements and provider context where published. The application form supports a review step and editing without storing a draft. A successful submit creates a private status receipt. The CLI review command updates the existing receipt status.

For local demos only, set `APP_DB` to a disposable path and `APP_DEMO_CATALOG=1` before starting the server, or run `python app.py seed-demo` against that disposable database. Seeding is idempotent, and all six examples are fictional. Do not enable demo seeding against production data. The next iteration still needs institution-managed publishing, role-based reviewer workflows, secure account-backed drafts and real-device testing.

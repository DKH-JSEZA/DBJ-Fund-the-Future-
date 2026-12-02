# DBJ Finance Finder

**The digital front door to development finance.** A Jamaican micro, small or medium business goes from
"is there help for me?" to approved money in a wallet in one day:

1. **Fit**: the owner describes the business once (model, size, sector, cash flow, risks). The platform
   classifies its size under the MSME Policy and gives an explainable readiness score and grade.
2. **Match**: every DBJ programme and government incentive is checked against the profile: 22 real
   programmes from DBJ, MIIC, EXIM Bank, TAJ, Jamaica Customs, JSEZA, JAMPRO and JBDC, each with its source.
3. **Ask**: an AI assistant answers from DBJ and partner-institution FAQs only, cites its sources, and hands
   the conversation to a facilitation officer on request.
4. **Apply, approve, get paid**: ranked best-fit loans can be applied for in one step. Strong, smaller
   applications are approved automatically in about a minute; the rest go to an officer for a same-day
   decision. Approved funds land in the client's wallet, where they can pay suppliers or move to a bank.

Built for St. Elizabeth, designed for the Caribbean: rules are settings, four languages (English, Spanish,
French, Haitian Creole), phone-first with no heavy front-end, an open JSON API, MIT-licensed.

> **Prototype status.** Identity (KYC), credit bureau, lender core banking and payment rails are **mocks**
> behind swappable interfaces. A banner says so on every page. Programme terms come from public sources
> (December 2026) and some are marked *indicative*; DBJ must confirm them before go-live.

## Live demo (no install)

`demo/index.html` is a single-file version of the client and officer journey that runs entirely in the
browser, with simulated data kept on the device. Open it directly, or rebuild it from the rule pack with
`python demo/build.py`. It mirrors the scoring, matching and decision logic, but has no server, real accounts
or Claude-written answers (the assistant uses FAQ retrieval).

## Quick start (5 minutes)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # defaults work for local development
alembic upgrade head              # create the database (SQLite locally)
python -m scripts.seed            # demo accounts, including Marcia the St. Elizabeth baker
uvicorn app.main:app --reload     # http://localhost:8000
```

Demo logins (password `Demo-Pass-2026`, created only outside production):

| Role | Email | What to try |
|---|---|---|
| Client | `marcia@bakery.demo` | My business → Save → Apply for M5 Rebuild J$2.5M → Wallet |
| Officer | `officer@dbj.demo` | Officer desk: referred applications, escalated chats, impact |
| Admin | `admin@dbj.demo` | Everything an officer sees, plus the audit log |

### Put it online for a demo (about 10 minutes, free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/DKH-JSEZA/DBJ-Fund-the-Future-/tree/feature/finance-finder)

Sign in to Render with GitHub, press **Deploy Blueprint**, and wait for the build. Render gives you a web address
(`https://dbj-finance-finder-….onrender.com`). Log in with `marcia@bakery.demo` (business owner) or `officer@dbj.demo`
(officer), password `Demo-Pass-2026`. The free plan sleeps when idle, so open the address a minute before you present.
Demo data resets on each restart (see `render.yaml`).

Or with Docker and PostgreSQL: `cp .env.example .env && docker compose up --build`.

Run the tests: `python -m pytest -q`

### AI assistant
Set `ANTHROPIC_API_KEY` in `.env` to have Claude (`claude-opus-5-5`) write grounded answers. Without a key
the assistant still works: it returns the best-matching FAQ answer. Only non-identifying facts (sector,
size, parish, needs) are sent to the model; never names, emails, TRNs or account numbers.

## Brand

The interface uses DBJ's navy (#293780) and gold (#8D6E26), sampled from the DBJ logo. To show the official
logo in the header, add it as `app/static/img/logo.png`. Colours are CSS variables at the top of
`app/static/css/app.css`.

## Architecture

```
Browser (phone-first HTML, ~10 KB CSS/JS, works without JavaScript)
   │
FastAPI app  ── app/routers/   pages (client, officer, auth) + open JSON API (/api/docs)
   │           app/services/  fit · matching · assistant · decisioning · wallet
   │           app/rules/     loads and validates the country rule pack
   │           app/integrations/  KYC · credit bureau · core banking · payments (mock adapters)
   │
PostgreSQL (SQLite for dev) via SQLAlchemy 2 + Alembic migrations
config/countries/jm/   programmes.yaml · scoring.yaml · faqs.yaml · lenders.yaml · reference.yaml
```

| Concern | Where | Notes |
|---|---|---|
| Programmes and eligibility | `config/countries/jm/programmes.yaml` | Declarative conditions (`field`, `op`, `value`). Validated at start-up. |
| Fit scoring | `scoring.yaml`, `app/services/fit.py` | Six weighted factors, each with explanation and tip. |
| Ranking | `app/services/matching.py` | Purpose, amount, cost, speed, priority sector, certainty; breakdown shown to user. |
| Same-day decision policy | `app/services/decisioning.py` | Auto-approve or refer. **Never auto-declines**: a person makes every decline, with reasons. |
| Wallet | `app/services/wallet.py` | Append-only ledger in integer cents; balance always derived. |
| Assistant | `app/services/assistant.py`, `faqs.yaml` | Grounded, cited, escalates to an officer. |
| Security | `app/security.py` | Argon2id, server-side sessions, CSRF, Fernet field encryption, lockout, audit log. |
| Languages | `app/locales/*.json` | Add a file to add a language. |

New country: copy `config/countries/jm` to `config/countries/<code>`, edit, set `COUNTRY_CODE=<code>`.

## Open API

Interactive docs at `/api/docs`.

- `GET /api/v1/programmes`: the full catalogue as open data.
- `POST /api/v1/fit/check`: anonymous fit check and ranked matches (nothing stored), for partner websites.
- `GET /api/v1/me/wallet`, `GET /api/v1/me/applications`: for a future mobile app.

## Data protection (Jamaica Data Protection Act, 2020)

- Consent captured and versioned at sign-up and again at application (sharing with the chosen lender and
  the credit check).
- TRN and account numbers encrypted at rest; masked in the officer view.
- Every officer view of client data, every decision and every money movement is in the audit log.
- Clients can download all their data (JSON) and delete their account from **Privacy**. Loan and ledger
  records are kept without personal identifiers for the legal retention period.

## Handover

See [docs/HANDOVER.md](docs/HANDOVER.md) for the production checklist, integration contracts and what DBJ
needs to decide. Sources for every programme are in [docs/SOURCES.md](docs/SOURCES.md). The two-minute demo
script is in [docs/DEMO.md](docs/DEMO.md).

## License

MIT. Free for every institution in the region.

# Handover notes for DBJ IT

## What is production-ready, and what is not

| Area | Status |
|---|---|
| Accounts, sessions, CSRF, password hashing, lockout | Ready, with the hardening items below |
| Data model and migrations (Alembic) | Ready |
| Rule pack (programmes, scoring, FAQs) | Ready as a mechanism. **Content needs DBJ sign-off.** |
| Fit scoring and ranking | Working; weights need review by DBJ credit risk |
| Same-day decision policy | Working; thresholds are settings (`AUTO_APPROVE_LIMIT_JMD`) |
| KYC, credit bureau, lender core banking, payment rails | **Mocks.** Need real adapters |
| AI assistant | Working with or without an API key; FAQ base needs DBJ review |
| Officer desk, audit log, impact snapshot | Working |
| Document upload | Not built. Next step (see roadmap) |

## Production checklist

1. **Secrets**: set `SECRET_KEY` (32+ random chars) and `DATA_ENCRYPTION_KEY` (Fernet). The app refuses to
   start in `APP_ENV=production` without them, without HTTPS or on SQLite. Move the encryption key to a
   KMS/HSM and add key rotation (Fernet `MultiFernet` supports rotation).
2. **Database**: PostgreSQL with encryption at rest and point-in-time recovery. Run `alembic upgrade head`
   on deploy. In `wallet.send_out`, add `SELECT ... FOR UPDATE` on the wallet row to serialise payouts.
3. **Hosting**: TLS at the load balancer; run several app containers (stateless; sessions are in the DB).
   Replace the per-account login lockout with an additional IP rate limit at the gateway.
4. **Staff accounts**: create officers with `python -m scripts.seed --officer EMAIL "Full Name"`. Add SSO
   (Azure AD / Entra ID) and MFA for staff before go-live; add OTP by SMS for clients.
5. **Logging**: ship application logs and the `audit_log` table to the SIEM. Do not log request bodies.
6. **Data Protection Act**: register as a data controller with the Information Commissioner, complete a
   DPIA, name the Data Protection Officer, agree data-sharing terms with each partner lender, and set
   retention periods for applications and ledger entries.
7. **Penetration test** before go-live.

## Integration contracts (app/integrations/base.py)

| Interface | Method(s) | Real-world candidates |
|---|---|---|
| `KycProvider` | `verify(full_name, trn, email)` | TAJ TRN validation, national ID (NIDS) when available, a KYC vendor |
| `CreditBureau` | `report(trn, declared_history)` | CreditInfo Jamaica, CRIF NM Credit Bureau |
| `CoreBanking` | `open_loan(lender, ref, amount, rate, tenor)` | Each AFI's loan origination API; DBJ's own system for on-lending and CEF |
| `PaymentRail` | `disburse(...)`, `transfer_out(...)` | JamClear-RTGS / ACH via the lender; JAM-DEX; WiPay for grants |

To add one: implement the Protocol, register it in `app/integrations/registry.py`, set e.g.
`CREDIT_BUREAU_PROVIDER=creditinfo`. No other code changes.

**Where the money is.** The wallet is a ledger view of funds the lender holds for the client (a
disbursement sub-account), not a DBJ-held e-money account. If DBJ wants a stored-value wallet, that needs
Bank of Jamaica payment-service authorisation; the ledger design already supports it.

## Decisions DBJ needs to make

1. Final programme terms where the catalogue says *indicative* (M5 Reboot and Refinance limits, MFI terms).
2. Auto-approval policy: limit, minimum grade, minimum bureau score, debt-service cover.
3. Which lenders connect first for same-day decisions, and the API standard they use.
4. Which agencies' grant applications to submit directly (e.g. MIIC payout.gov.jm) versus link out.
5. Who owns and updates `faqs.yaml` and `programmes.yaml` (suggested: DBJ product team, monthly review).

## Roadmap

1. Document intake: photo/PDF upload with automatic extraction into the application.
2. SMS/WhatsApp notifications at each status change; OTP login.
3. Partner lender portal: application tracker with one live status between bank and DBJ.
4. CEF guarantee triage: pre-check guarantee claims so people review the hard ones.
5. Impact reporter for funders: outcomes, not just dollars out (jobs, revenue at 6 and 12 months).
6. Offline-tolerant PWA for weak signal after storms.

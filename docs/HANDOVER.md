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
| `KycProvider` | `verify(full_name, trn, email)` | TAJ TRN validation, a KYC vendor (used only when NIDS is not given) |
| `NidsProvider` | `verify_number(nin, name)`, `verify_card(image, type, name)` | NIRA's NIDS verification service; an ID-document OCR vendor for card photos |
| `CreditBureau` | `report(trn, declared_history)` | CreditInfo Jamaica, CRIF NM Credit Bureau |
| `CoreBanking` | `open_loan(lender, ref, amount, rate, tenor)` | Each AFI's loan origination API; DBJ's own system for on-lending and CEF |
| `PaymentRail` | `disburse(...)`, `transfer_out(...)` | JamClear-RTGS / ACH via the lender; JAM-DEX; WiPay for grants |

To add one: implement the Protocol, register it in `app/integrations/registry.py`, set e.g.
`CREDIT_BUREAU_PROVIDER=creditinfo`. No other code changes.

**Where the money is.** The wallet is a ledger view of funds the lender holds for the client (a
disbursement sub-account), not a DBJ-held e-money account. If DBJ wants a stored-value wallet, that needs
Bank of Jamaica payment-service authorisation; the ledger design already supports it.

## Designed for low connectivity and low digital and financial literacy

Lack of data, unfamiliar forms and unfamiliar loan terms tend to stop the same people at the same moment,
so the Fit step tackles all three together:

- **Short and plain.** Fit is three steps (your business, your money, what you need) with a progress bar,
  plain-language questions and a "why we ask" line under the hard ones. Detail fields are optional and
  folded away; yearly sales default to a normal month times twelve.
- **NIDS replaces paperwork.** Type the National ID number or upload a photo of the card. Once NIDS confirms it,
  no other documents are needed to apply, the linked TRN is filled in, and NIDS stands in for the KYC check.
  Configure in `reference.yaml` (`nids.nin_pattern`, `nids.waives_documents`). Card photos are encrypted at rest
  in `UPLOAD_DIR` (use object storage in production) and removed on erasure.
- **Save and resume, offline-tolerant.** Answers save on the phone as people type (never ID numbers or files),
  so a dropped connection loses nothing; sending while offline is held back with a clear message.
  Server-rendered pages work without JavaScript; card photos are shrunk on the phone before upload.
- **True cost at the point of decision.** Every loan shows the monthly payment and the total paid back,
  including interest, and the apply page recalculates it live.
- **Readiness checklist** on the matches page, with what to do next for each unticked item.
- **Trust and other ways in.** Home page explains how to spot a loan scam and offers a same-day officer
  call-back or a partner office where staff complete the form with the person (assisted digital).

Next steps worth funding: USSD/WhatsApp entry for the first questions, zero-rating with telcos, and
officer-assisted applications made on behalf of a walk-in client.

## Languages, currencies, location and imagery

- **Languages:** English, Jamaican Patois, Spanish, French and Haitian Creole (`app/locales/*.json`; missing keys fall back
  to English). The Patois and Creole strings were drafted for the prototype: have native speakers review them before launch.
- **Currencies:** USD is the base for rates; people can view and type amounts in USD, JMD, XCD, TTD or GBP.
  Storage, loans and the wallet stay in JMD. Rates come from the Bank of Jamaica daily counter rates (`FX_PROVIDER=boj`,
  cached `FX_CACHE_HOURS`), falling back to the dated snapshot in `config/countries/jm/fx.yaml`, and the page footer
  shows the rate and its date. The BOJ page is HTML, so `app/services/fx.py::parse_boj` should be pointed at a BOJ data
  feed if one is agreed.
- **Location:** the Fit form can pin the business on a map. With `GOOGLE_MAPS_API_KEY` set (restrict it by HTTP referrer)
  people can open Google Maps; otherwise a built-in Jamaica map and "use my location" work with no extra data.
  A landmark-style directions field covers addresses that don't have a street number. The pin suggests the parish.
- **Imagery:** the illustrations in `app/static/img/illus/` were drawn for this project and are free to use. To use
  photos instead, add licensed files to `app/static/img/photos/` (see the README there).

## Decisions DBJ needs to make

1. Final programme terms where the catalogue says *indicative* (M5 Reboot and Refinance limits, MFI terms).
2. Auto-approval policy: limit, minimum grade, minimum bureau score, debt-service cover.
3. Which lenders connect first for same-day decisions, and the API standard they use.
4. Which agencies' grant applications to submit directly (e.g. MIIC payout.gov.jm) versus link out.
5. NIDS: confirm the number format and verification API with NIRA, and whether NIDS should waive all documents or only identity ones.
6. Who owns and updates `faqs.yaml` and `programmes.yaml` (suggested: DBJ product team, monthly review).

## Roadmap

1. Document intake: photo/PDF upload with automatic extraction into the application.
2. SMS/WhatsApp notifications at each status change; OTP login.
3. Partner lender portal: application tracker with one live status between bank and DBJ.
4. CEF guarantee triage: pre-check guarantee claims so people review the hard ones.
5. Impact reporter for funders: outcomes, not just dollars out (jobs, revenue at 6 and 12 months).
6. Offline-tolerant PWA for weak signal after storms.

## Fund Finder on WhatsApp

The home page "Talk to a Fund Finder" tile offers **web chat** or **WhatsApp**. Both use the same assistant, which
answers only from `config/countries/jm/faqs.yaml` (with Claude if `ANTHROPIC_API_KEY` is set, otherwise the best
matching FAQ), and cites the source. Typing PERSON on WhatsApp, or asking for a person, gets a hand-off message.

To switch WhatsApp on: create a Meta app with the WhatsApp product, add the business phone number, then set
`WHATSAPP_TOKEN` (a permanent system-user token), `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`,
`WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_NUMBER` (the public number, digits only). In Meta, set the webhook callback to
`https://<site>/webhooks/whatsapp` with the same verify token and subscribe to `messages`. Message text is never
stored; only message ids and the FAQ ids used are logged. Every webhook call is checked against the app secret.

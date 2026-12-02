"""Step 4 - Apply, decide and disburse the same day.

Policy (all thresholds are settings):
- The system can APPROVE automatically, or REFER to a facilitation officer. It never
  declines automatically: a human makes every decline, with reasons (fair lending).
- Every application gets an approval tier by amount (approval_tiers in scoring.yaml): same day up to
  J$2.5M, then 2 (to J$10M), 5 (to J$25M) and 10 business days. Only auto tiers can be approved automatically.
- Auto-approve when: KYC passes, bureau score >= 600 with no delinquencies, Fit grade A or B,
  debt-service cover >= 1.25 at the programme's rate and term, the amount is in an auto tier and
  <= AUTO_APPROVE_LIMIT_JMD (an overall safety cap), and the lender supports same-day decisions.
- On approval: lender books the loan (core banking), funds are disbursed to the wallet.
"""
import secrets
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import get_settings
from app.integrations import registry
from app.integrations.base import KycResult
from app.models import Application, Business, User, utcnow
from app.rules.engine import RulePack
from app.security import audit, decrypt_field
from app.services import fit as fitsvc
from app.services import tiers
from app.services import wallet as walletsvc
from app.services.money import from_cents


def new_reference() -> str:
    return f"DBJ-{datetime.now():%y%m%d}-{secrets.token_hex(3).upper()}"


def run_checks(db: Session, app: Application, user: User, biz: Business, rules: RulePack) -> Application:
    settings = get_settings()
    trn = decrypt_field(biz.trn_encrypted)
    profile = fitsvc.build_profile(biz, rules)
    fit = fitsvc.assess(profile, rules)
    if biz.nids_status == "verified":  # NIDS already confirmed identity, address and TRN
        kyc = KycResult(passed=True, reference=biz.nids_reference or "NIDS", notes=["Verified with National ID (NIDS)."])
    else:
        kyc = registry.kyc().verify(user.full_name, trn, user.email)
    bureau = registry.credit_bureau().report(trn, biz.credit_history)
    tenor = app.tenor_months or 60
    dscr, payment = fitsvc.debt_service_cover(profile, from_cents(app.amount_cents), app.rate_pct or 9.0,
                                              max(tenor - app.moratorium_months, 1))
    lender = rules.lender(app.lender)
    tier = tiers.tier_for(from_cents(app.amount_cents), rules)

    checks = {
        "kyc": {"passed": kyc.passed, "reference": kyc.reference, "notes": kyc.notes},
        "credit_bureau": {"score": bureau.score, "delinquencies": bureau.delinquencies, "reference": bureau.reference},
        "fit": {"grade": fit["risk_grade"], "score": fit["readiness_score"]},
        "affordability": {"dscr": round(dscr, 2), "monthly_payment": round(payment, 2)},
        "same_day_lender": bool(lender and lender.get("same_day")),
        "within_auto_limit": tier.get("auto", False) and app.amount_cents <= settings.auto_approve_limit_jmd * 100,
        "approval_tier": tier["name"],
        "tax_compliant": biz.tax_compliant,
    }
    app.checks = checks
    app.approval_tier = tier["name"]
    app.decision_due_at = tiers.due_by(app.created_at or utcnow(), tier.get("business_days", 0))
    app.risk_grade = fit["risk_grade"]

    reasons = []
    if not kyc.passed:
        reasons += kyc.notes or ["Identity check needs review."]
    if bureau.score < 600 or bureau.delinquencies:
        reasons.append("Credit bureau report needs an officer's review.")
    if fit["risk_grade"] not in ("A", "B"):
        reasons.append(f"Fit grade {fit['risk_grade']} needs an officer's review.")
    if dscr < 1.25:
        reasons.append(f"Cash flow covers the repayment {dscr:.2f} times (target 1.25).")
    if not checks["within_auto_limit"]:
        reasons.append(f"Loans of this size are decided by an officer: {tier['label'].lower()}.")
    if not checks["same_day_lender"]:
        reasons.append("This lender is not yet connected for instant decisions.")
    if not biz.tax_compliant:
        reasons.append("A Tax Compliance Letter is needed before disbursement.")

    if reasons:
        app.status = "referred"
        app.decision_reason = " ".join(reasons)
        audit(db, None, "application.referred", "application", app.id, reasons=reasons)
    else:
        approve(db, app, user, decided_by="system",
                reason="Automatically approved: all same-day checks passed.")
    return app


def approve(db: Session, app: Application, client: User, decided_by: str, reason: str) -> Application:
    app.status = "approved"
    app.decided_by = decided_by
    app.decided_at = utcnow()
    app.decision_reason = reason
    audit(db, None if decided_by == "system" else db.get(User, decided_by), "application.approved",
          "application", app.id, decided_by=decided_by)
    disburse(db, app, client)
    return app


def decline(db: Session, app: Application, officer: User, reason: str) -> Application:
    app.status = "declined"
    app.decided_by = officer.id
    app.decided_at = utcnow()
    app.decision_reason = reason
    audit(db, officer, "application.declined", "application", app.id, reason=reason)
    return app


def disburse(db: Session, app: Application, client: User) -> None:
    loan = registry.core_banking().open_loan(app.lender, app.reference, app.amount_cents, app.rate_pct, app.tenor_months)
    pay = registry.payments().disburse(loan.account_ref, app.amount_cents)
    if not pay.success:
        app.status = "approved"
        app.decision_reason = (app.decision_reason or "") + " Disbursement pending: " + pay.message
        return
    wallet = walletsvc.get_or_create_wallet(db, client)
    walletsvc.credit(db, wallet, app.amount_cents, "disbursement",
                     f"{app.programme_name} via {app.lender}", external_ref=pay.reference,
                     application_id=app.id, counterparty=app.lender)
    app.loan_account_ref = loan.account_ref
    app.status = "disbursed"
    app.disbursed_at = utcnow()
    audit(db, None, "wallet.disbursement", "application", app.id, amount_cents=app.amount_cents, ref=pay.reference)

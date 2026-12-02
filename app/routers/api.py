"""Open JSON API (OpenAPI docs at /api/docs).

- Public, read-only programme catalogue so any partner bank or agency can consume it.
- Anonymous quick fit check (nothing stored) for embedding in partner websites.
- Authenticated "me" endpoints for a future mobile app.
- Partner application status endpoint (to be secured with partner API keys / mTLS before go-live).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Application, Business, User, WalletEntry
from app.rules.engine import get_rules
from app.security import current_user
from app.services import fit as fitsvc
from app.services import matching
from app.services import wallet as walletsvc

router = APIRouter(prefix="/api/v1", tags=["api"])


@router.get("/programmes", summary="Programme and incentive catalogue (open data)")
def programmes():
    rules = get_rules()
    return {"version": rules.version, "currency": "JMD", "programmes": rules.programmes}


class QuickCheck(BaseModel):
    sector: str = Field(examples=["agro_processing"])
    parish: str = Field("St. Elizabeth")
    registration_type: str = "sole_trader"
    business_model: str = "b2c"
    years_operating: float = 3
    employees: int = 4
    annual_revenue_jmd: float = 9_000_000
    monthly_inflow_jmd: float = 900_000
    monthly_outflow_jmd: float = 650_000
    existing_debt_monthly_jmd: float = 0
    collateral_value_jmd: float = 0
    credit_history: str = "none"
    tax_compliant: bool = True
    jamaican_owned_pct: int = 100
    exporter: bool = False
    hurricane_affected: bool = True
    funding_need_jmd: float = 2_500_000
    funding_purpose: str = "rebuild"
    funding_purposes: list[str] = []  # optional: everything the money is for; the first is the main one


@router.post("/fit/check", summary="Anonymous fit check and ranked matches (nothing is stored)")
def quick_check(body: QuickCheck):
    rules = get_rules()
    ref = rules.reference
    for field, allowed in (("sector", ref["sectors"]), ("funding_purpose", ref["purposes"]),
                           ("credit_history", ref["credit_history"]), ("registration_type", ref["registration_types"]),
                           ("business_model", ref["business_models"])):
        if getattr(body, field) not in allowed:
            raise HTTPException(422, f"{field} must be one of {list(allowed)}")
    b = Business(
        sector=body.sector, parish=body.parish, registration_type=body.registration_type, business_model=body.business_model,
        years_operating=body.years_operating, employees=body.employees,
        annual_revenue_cents=int(body.annual_revenue_jmd * 100), monthly_inflow_cents=int(body.monthly_inflow_jmd * 100),
        monthly_outflow_cents=int(body.monthly_outflow_jmd * 100),
        existing_debt_monthly_cents=int(body.existing_debt_monthly_jmd * 100),
        collateral_value_cents=int(body.collateral_value_jmd * 100), credit_history=body.credit_history,
        tax_compliant=body.tax_compliant, jamaican_owned_pct=body.jamaican_owned_pct, exporter=body.exporter,
        women_owned=False, youth_owned=False, digital_payments=False,
        hurricane_affected=body.hurricane_affected, damage_estimate_cents=0,
        funding_need_cents=int(body.funding_need_jmd * 100), funding_purpose=body.funding_purpose,
        funding_purposes=[x for x in body.funding_purposes if x in ref["purposes"]] or [body.funding_purpose])
    profile = fitsvc.build_profile(b, rules)
    return {"fit": fitsvc.assess(profile, rules), "matches": matching.split(matching.match(profile, rules)),
            "rules_version": rules.version}


@router.get("/me/wallet", summary="Signed-in client's wallet balance and ledger")
def my_wallet(db: Session = Depends(get_db), user: User = Depends(current_user)):
    w = walletsvc.get_or_create_wallet(db, user)
    db.commit()
    entries = db.scalars(select(WalletEntry).where(WalletEntry.wallet_id == w.id).order_by(WalletEntry.created_at.desc())).all()
    return {"currency": w.currency, "balance_cents": walletsvc.balance_cents(db, w),
            "entries": [{"id": e.id, "kind": e.kind, "amount_cents": e.amount_cents, "description": e.description,
                         "counterparty": e.counterparty, "reference": e.external_ref, "status": e.status,
                         "created_at": e.created_at.isoformat()} for e in entries]}


@router.get("/me/applications", summary="Signed-in client's applications and live status")
def my_applications(db: Session = Depends(get_db), user: User = Depends(current_user)):
    apps = db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.created_at.desc())).all()
    return [{"reference": a.reference, "programme": a.programme_name, "lender": a.lender, "amount_cents": a.amount_cents,
             "status": a.status, "decision_reason": a.decision_reason,
             "created_at": a.created_at.isoformat(), "disbursed_at": a.disbursed_at.isoformat() if a.disbursed_at else None}
            for a in apps]

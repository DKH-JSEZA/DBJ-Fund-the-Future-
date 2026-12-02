"""Client journey: business profile (Fit) -> matches -> assistant -> apply -> wallet."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import (Application, AuditLog, Business, ChatMessage, Consent, Escalation, FitAssessment, User,
                        UserSession, WalletEntry, utcnow)
from app.rules.engine import get_rules
from app.security import audit, current_user, current_user_optional, decrypt_field, encrypt_field, mask, verify_csrf
from app.services import assistant as assistant_svc
from app.services import decisioning
from app.services import fit as fitsvc
from app.services import matching
from app.services import nids as nidssvc
from app.services import tiers
from app.services import wallet as walletsvc
from app.services import fx
from app.services import guest
from starlette.datastructures import FormData
from app.services.money import fmt, from_cents, repayment_schedule, to_cents
from app.config import get_settings
from app.web import render

router = APIRouter(include_in_schema=False)

BOOL_FIELDS = ("tax_compliant", "women_owned", "youth_owned", "exporter", "digital_payments", "hurricane_affected")
MONEY_FIELDS = ("annual_revenue", "monthly_inflow", "monthly_outflow", "existing_debt_monthly",
                "collateral_value", "damage_estimate", "funding_need")


def _client(user: User = Depends(current_user)) -> User:
    if user.role != "client":
        raise HTTPException(403, "This page is for business owners. Officers use the officer desk.")
    return user


def _business(db: Session, user: User) -> Business | None:
    return db.scalar(select(Business).where(Business.owner_id == user.id))


def _latest_fit(db: Session, biz: Business) -> FitAssessment | None:
    return db.scalar(select(FitAssessment).where(FitAssessment.business_id == biz.id)
                     .order_by(FitAssessment.created_at.desc()).limit(1))


# ------------------------------------------------------------------ Step 1: Fit
def _guest_ok(user: User | None) -> None:
    if user and user.role != "client":
        raise HTTPException(403, "This page is for business owners. Officers use the officer desk.")


def _guest_biz(request: Request, rules) -> Business | None:
    """Rebuild a guest's business from their signed fit-check cookie. Never saved to the database."""
    items = guest.unpack(request.cookies.get(guest.COOKIE))
    if not items:
        return None
    biz = Business(sector="services", parish="Kingston")
    errors = _fill(biz, FormData(items), rules)
    return None if errors else biz


@router.get("/business")
def business_form(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user_optional)):
    _guest_ok(user)
    biz = _business(db, user) if user else _guest_biz(request, get_rules())
    pre = request.query_params.get("for", "")
    preselect = pre if pre in get_rules().reference["purposes"] else ""
    return render(request, "client/business.html", biz=biz, preselect=preselect, trn_masked=mask(decrypt_field(biz.trn_encrypted)) if biz else "",
                  nin_masked=mask(decrypt_field(biz.nin_encrypted)) if biz else "", errors=[], notes=[])


def _fill(biz: Business, form, rules) -> list[str]:
    """Copy the Fit form answers onto a business. Shared by account holders and guests."""
    errors = []
    ref = rules.reference
    biz.name = (form.get("name") or "").strip()[:200]
    if not biz.name:
        errors.append("Enter your business name.")
    chosen = [v for v in form.getlist("funding_purposes") if v in ref["purposes"]]
    if not chosen and form.get("funding_purpose") in ref["purposes"]:
        chosen = [form.get("funding_purpose")]  # older clients and the API send a single purpose
    if not chosen:
        errors.append("Choose at least one thing the money is for.")
    else:
        biz.funding_purposes, biz.funding_purpose = chosen, chosen[0]
    for key, allowed in (("sector", ref["sectors"]), ("registration_type", ref["registration_types"]),
                         ("business_model", ref["business_models"]), ("credit_history", ref["credit_history"])):
        v = form.get(key)
        if v not in allowed:
            errors.append(f"Choose a valid option for {key.replace('_', ' ')}.")
        else:
            setattr(biz, key, v)
    parish = form.get("parish")
    if parish not in ref["parishes"]:
        errors.append("Choose your parish.")
    else:
        biz.parish = parish
    biz.description = (form.get("description") or "").strip()[:2000]
    biz.location_note = (form.get("location_note") or "").strip()[:300]
    try:
        lat, lng = float(form.get("location_lat") or "nan"), float(form.get("location_lng") or "nan")
        # keep only pins inside Jamaica's bounding box (with a little sea around it)
        ok = 17.5 <= lat <= 18.7 and -78.6 <= lng <= -76.0
        biz.location_lat, biz.location_lng = (round(lat, 6), round(lng, 6)) if ok else (biz.location_lat, biz.location_lng)
    except ValueError:
        pass
    try:
        biz.years_operating = max(0.0, float(form.get("years_operating") or 0))
        biz.employees = max(0, int(form.get("employees") or 0))
        biz.jamaican_owned_pct = min(100, max(0, int(form.get("jamaican_owned_pct") or 100)))
        for f in MONEY_FIELDS:
            raw, old = form.get(f), getattr(biz, f + "_cents", None) or 0
            shown = f"{fx.from_jmd(old / 100):,.0f}" if old else ""
            # unchanged figures keep their exact JMD value instead of drifting through a currency round trip
            if (raw or "").strip() != shown:
                setattr(biz, f + "_cents", max(0, fx.parse_to_jmd_cents(raw)))
    except ValueError:
        errors.append("Numbers only, please, in the amount and count fields.")
    if not biz.annual_revenue_cents and biz.monthly_inflow_cents:
        biz.annual_revenue_cents = biz.monthly_inflow_cents * 12  # "rough is fine": a normal month times twelve
    for f in BOOL_FIELDS:
        setattr(biz, f, form.get(f) == "on")
    return errors


@router.post("/business", dependencies=[Depends(verify_csrf)])
async def business_save(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user_optional)):
    _guest_ok(user)
    form = await request.form()
    rules = get_rules()
    if not user:  # guest fit check: nothing stored server-side, answers ride in a signed cookie
        biz = Business(sector="services", parish="Kingston")
        errors = _fill(biz, form, rules)
        if errors:
            return render(request, "client/business.html", status_code=400, biz=biz, trn_masked="", nin_masked="",
                          errors=errors, notes=[])
        resp = RedirectResponse("/matches", status_code=303)
        guest.set_cookie(resp, guest.pack(form))
        return resp
    biz = _business(db, user) or Business(owner_id=user.id, sector="services", parish="Kingston")
    errors = _fill(biz, form, rules)
    trn = (form.get("trn") or "").replace("-", "").replace(" ", "")
    if trn:
        if not trn.isdigit() or len(trn) != 9:
            errors.append("Your TRN should be 9 digits.")
        else:
            biz.trn_encrypted = encrypt_field(trn)
    nin = nidssvc.clean_nin(form.get("nin"))
    if nin and not nidssvc.nin_valid(nin, rules):
        errors.append("Your National ID number should be digits only, as printed on your NIDS card.")
    upload = None
    card = form.get("nids_card")
    if not nin and card is not None and getattr(card, "filename", ""):
        data = await card.read()
        ctype = (card.content_type or "").split(";")[0]
        if ctype not in nidssvc.ALLOWED_TYPES:
            errors.append("Upload the National ID card as a photo (JPG, PNG or WebP) or a PDF.")
        elif len(data) > get_settings().upload_max_bytes:
            errors.append("That photo is too large. Try a smaller photo, under 3 MB.")
        else:
            upload = (data, ctype)
    if errors:
        db.rollback()
        return render(request, "client/business.html", status_code=400, biz=biz, trn_masked="", nin_masked="",
                      errors=errors, notes=[])
    db.add(biz)
    db.flush()
    notes = nidssvc.apply(biz, user, nin, upload)
    if nin or upload:
        audit(db, user, "nids.checked", "business", biz.id, request=request, method=biz.nids_method, status=biz.nids_status)
    profile = fitsvc.build_profile(biz, rules)
    result = fitsvc.assess(profile, rules)
    matches = matching.match(profile, rules)
    db.add(FitAssessment(business_id=biz.id, size_class=result["size_class"], readiness_score=result["readiness_score"],
                         risk_grade=result["risk_grade"], factors=result["factors"], matches=matches,
                         rules_version=rules.version))
    audit(db, user, "business.saved", "business", biz.id, request=request)
    db.commit()
    if notes:  # NIDS couldn't confirm: say why, keep everything else saved
        return render(request, "client/business.html", status_code=200, biz=biz,
                      trn_masked=mask(decrypt_field(biz.trn_encrypted)), nin_masked="", errors=[], notes=notes)
    return RedirectResponse("/matches", status_code=303)


# ------------------------------------------------------------------ Step 2 & 4: matches, ranked
def import_guest_fit(db: Session, user: User, request: Request) -> bool:
    """After sign-up or log-in, turn a guest's fit check into their saved business profile."""
    if user.role != "client" or _business(db, user):
        return False
    rules = get_rules()
    items = guest.unpack(request.cookies.get(guest.COOKIE))
    if not items:
        return False
    biz = Business(owner_id=user.id, sector="services", parish="Kingston")
    if _fill(biz, FormData(items), rules):
        return False
    db.add(biz)
    db.flush()
    profile = fitsvc.build_profile(biz, rules)
    result = fitsvc.assess(profile, rules)
    db.add(FitAssessment(business_id=biz.id, size_class=result["size_class"], readiness_score=result["readiness_score"],
                         risk_grade=result["risk_grade"], factors=result["factors"],
                         matches=matching.match(profile, rules), rules_version=rules.version))
    audit(db, user, "business.saved", "business", biz.id, request=request, source="guest_fit_check")
    db.commit()
    return True


@router.get("/matches")
def matches_page(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user_optional)):
    _guest_ok(user)
    biz = _business(db, user) if user else _guest_biz(request, get_rules())
    if not biz:
        return RedirectResponse("/business", status_code=303)
    rules = get_rules()
    profile = fitsvc.build_profile(biz, rules)
    fit = fitsvc.assess(profile, rules)
    found = matching.match(profile, rules)
    for m in found:
        m["documents_needed"] = nidssvc.documents_needed(biz, m["documents"], rules)
        m["tier"] = tiers.tier_for(m["suggested_amount"] or 0, rules) if m["kind"] == "loan" else None
    groups = matching.split(found)
    return render(request, "client/matches.html", biz=biz, fit=fit, profile=profile,
                  checklist=fitsvc.readiness_checklist(profile, biz), approval_tiers=tiers.tiers(rules), guest=not user, **groups)


# ------------------------------------------------------------------ Apply
@router.get("/apply/{programme_id}")
def apply_form(programme_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(_client)):
    biz = _business(db, user)
    rules = get_rules()
    prog = rules.programme(programme_id)
    if not biz or not prog or prog["kind"] != "loan":
        raise HTTPException(404, "That programme isn't available to apply for here.")
    profile = fitsvc.build_profile(biz, rules)
    m = next(x for x in matching.match(profile, rules) if x["id"] == programme_id)
    if m["status"] == "not_eligible":
        raise HTTPException(400, "Your business profile doesn't meet this programme's requirements yet.")
    lenders = [l for l in prog.get("delivered_by", []) if rules.lender(l)] or prog.get("delivered_by", [])
    has_share_consent = db.scalar(select(Consent).where(Consent.user_id == user.id, Consent.purpose == "share_with_lenders",
                                                        Consent.withdrawn_at.is_(None))) is not None
    return render(request, "client/apply.html", prog=prog, m=m, biz=biz, lenders=lenders,
                  has_share_consent=has_share_consent, trn_on_file=bool(biz.trn_encrypted),
                  docs=nidssvc.documents_needed(biz, prog.get("documents", []), rules),
                  approval_tiers=tiers.tiers(rules), errors=[])


@router.post("/apply/{programme_id}", dependencies=[Depends(verify_csrf)])
def apply_submit(programme_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(_client),
                 amount: str = Form(...), tenor_months: int = Form(60), lender: str = Form(...),
                 purpose: str = Form(""), consent_share: bool = Form(False), consent_bureau: bool = Form(False),
                 declaration: bool = Form(False)):
    biz = _business(db, user)
    rules = get_rules()
    prog = rules.programme(programme_id)
    if not biz or not prog or prog["kind"] != "loan":
        raise HTTPException(404, "That programme isn't available to apply for here.")
    errors = []
    try:
        amt = fx.parse_to_jmd_cents(amount)
    except ValueError:
        amt = 0
    # amounts typed in another currency can land a few cents past a limit after conversion
    if prog.get("amount_max") and prog["amount_max"] * 100 < amt <= prog["amount_max"] * 100.5:
        amt = prog["amount_max"] * 100
    if prog.get("amount_min") and prog["amount_min"] * 99.5 <= amt < prog["amount_min"] * 100:
        amt = prog["amount_min"] * 100
    if amt <= 0:
        errors.append("Enter the amount you want to borrow.")
    if prog.get("amount_max") and amt > prog["amount_max"] * 100:
        errors.append(f"The most this programme lends is {fmt(prog['amount_max'] * 100)}.")
    if prog.get("amount_min") and amt < prog["amount_min"] * 100:
        errors.append(f"The least this programme lends is {fmt(prog['amount_min'] * 100)}.")
    max_tenor = prog.get("tenor_max_months") or 60
    tenor_months = max(1, min(tenor_months, max_tenor))
    if lender not in prog.get("delivered_by", []):
        errors.append("Choose a lender from the list.")
    if not (consent_share and consent_bureau and declaration):
        errors.append("Please tick all three boxes so the lender can assess your application.")
    if not biz.trn_encrypted:
        errors.append("Add your TRN or National ID (NIDS) number on the My business page first. Lenders need it for identity and credit checks.")
    if errors:
        profile = fitsvc.build_profile(biz, rules)
        m = next(x for x in matching.match(profile, rules) if x["id"] == programme_id)
        return render(request, "client/apply.html", status_code=400, prog=prog, m=m, biz=biz,
                      lenders=prog.get("delivered_by", []), has_share_consent=False, trn_on_file=bool(biz.trn_encrypted),
                      docs=nidssvc.documents_needed(biz, prog.get("documents", []), rules),
                      approval_tiers=tiers.tiers(rules), errors=errors)
    for purpose_key in ("share_with_lenders", "credit_check"):
        db.add(Consent(user_id=user.id, purpose=purpose_key, policy_version="2026-12"))
    app = Application(reference=decisioning.new_reference(), user_id=user.id, business_id=biz.id,
                      programme_id=prog["id"], programme_name=prog["name"], kind="loan", lender=lender,
                      amount_cents=amt, tenor_months=tenor_months, moratorium_months=prog.get("moratorium_months", 0) or 0,
                      rate_pct=prog.get("rate_pct") or 9.0, guarantee_pct=prog.get("guarantee_pct", 0) or 0,
                      purpose=purpose.strip()[:2000], status="under_review")
    db.add(app)
    db.flush()
    audit(db, user, "application.submitted", "application", app.id, request=request, programme=prog["id"])
    decisioning.run_checks(db, app, user, biz, rules)
    db.commit()
    return RedirectResponse(f"/applications/{app.id}", status_code=303)


@router.get("/applications")
def applications(request: Request, db: Session = Depends(get_db), user: User = Depends(_client)):
    apps = db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.created_at.desc())).all()
    return render(request, "client/applications.html", apps=apps)


@router.get("/applications/{app_id}")
def application_detail(app_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(_client)):
    app = db.get(Application, app_id)
    if not app or app.user_id != user.id:
        raise HTTPException(404, "Application not found.")
    schedule = repayment_schedule(from_cents(app.amount_cents), app.rate_pct, app.tenor_months, app.moratorium_months) \
        if app.status in ("approved", "disbursed") else []
    return render(request, "client/application.html", app=app, schedule=schedule)


# ------------------------------------------------------------------ Wallet
BANKS = ["JN Bank", "NCB", "Scotiabank Jamaica", "Sagicor Bank", "First Global Bank", "JMMB Bank", "CIBC Caribbean",
         "Credit union"]

@router.get("/wallet")
def wallet_page(request: Request, db: Session = Depends(get_db), user: User = Depends(_client), msg: str | None = None,
                err: str | None = None):
    w = walletsvc.get_or_create_wallet(db, user)
    db.commit()
    entries = db.scalars(select(WalletEntry).where(WalletEntry.wallet_id == w.id).order_by(WalletEntry.created_at.desc())).all()
    loans = db.scalars(select(Application).where(Application.user_id == user.id, Application.status == "disbursed")).all()
    next_payments = [{"app": a, **walletsvc.loan_tracker(db, w, a)} for a in loans]
    biz = _business(db, user)
    where = f"{biz.location_lat},{biz.location_lng}" if biz and biz.location_lat else (f"{biz.parish}, Jamaica" if biz else "Jamaica")
    near_url = "https://www.google.com/maps/search/?api=1&query=" + quote(f"bank near {where}")
    return render(request, "client/wallet.html", balance=walletsvc.balance_cents(db, w), entries=entries,
                  next_payments=next_payments, msg=msg, err=err, banks=BANKS, near_url=near_url,
                  pickup_default=(biz.parish if biz else ""))


@router.post("/wallet/repay", dependencies=[Depends(verify_csrf)])
def wallet_repay(request: Request, db: Session = Depends(get_db), user: User = Depends(_client),
                 app_id: str = Form(...), amount: str = Form(...)):
    app = db.get(Application, app_id)
    if not app or app.user_id != user.id or app.status != "disbursed":
        raise HTTPException(404, "Loan not found.")
    w = walletsvc.get_or_create_wallet(db, user)
    try:
        e = walletsvc.repay(db, w, app, fx.parse_to_jmd_cents(amount))
    except (walletsvc.InsufficientFunds, walletsvc.PaymentFailed) as ex:
        db.rollback()
        return RedirectResponse(f"/wallet?err={ex}#loans", status_code=303)
    except ValueError:
        return RedirectResponse("/wallet?err=Enter a valid amount.#loans", status_code=303)
    audit(db, user, "loan.repayment", "application", app.id, request=request, amount_cents=-e.amount_cents, ref=e.external_ref)
    db.commit()
    return RedirectResponse(f"/wallet?msg=Payment received by {app.lender}. Reference {e.external_ref}#loans", status_code=303)


@router.get("/applications/{app_id}/schedule.csv")
def schedule_csv(app_id: str, db: Session = Depends(get_db), user: User = Depends(_client)):
    import csv
    import io
    app = db.get(Application, app_id)
    if not app or app.user_id != user.id or app.status not in ("approved", "disbursed"):
        raise HTTPException(404, "Application not found.")
    tr = walletsvc.loan_tracker(db, walletsvc.get_or_create_wallet(db, user), app)
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow([f"Repayment schedule: {app.programme_name}", app.reference, app.lender])
    wr.writerow([f"Amount J${from_cents(app.amount_cents):,.2f}", f"Rate {app.rate_pct}% a year", f"{app.tenor_months} months",
                 f"{app.moratorium_months} months interest-only" if app.moratorium_months else ""])
    wr.writerow(["Month", "Due date", "Payment (J$)", "Interest (J$)", "Principal (J$)", "Balance after (J$)", "Status"])
    for r in tr["schedule"]:
        wr.writerow([r["month"], r["due"].date().isoformat(), f"{r['payment']:.2f}", f"{r['interest']:.2f}",
                     f"{r['principal']:.2f}", f"{r['balance']:.2f}", r["status"]])
    wr.writerow(["Total", "", f"{tr['total']:.2f}", "", "", "", f"Paid so far J${tr['paid']:,.2f}"])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="repayment-schedule-{app.reference}.csv"'})


@router.post("/wallet/split", dependencies=[Depends(verify_csrf)])
async def wallet_split(request: Request, db: Session = Depends(get_db), user: User = Depends(_client)):
    """Share the wallet across several destinations in one go: supplier, prepaid card, JAM-DEX and own bank.
    Every part is checked first; if any part fails, nothing is sent."""
    f = await request.form()
    w = walletsvc.get_or_create_wallet(db, user)
    bal = walletsvc.balance_cents(db, w)

    def amt(key: str) -> int:
        raw = str(f.get(key, "")).strip()
        return fx.parse_to_jmd_cents(raw) if raw else 0
    try:
        legs = [("supplier_payment", amt("sup_amount"), str(f.get("sup_bank", "")), str(f.get("sup_account", "")),
                 str(f.get("sup_payee", "")) or "Supplier", str(f.get("sup_memo", ""))),
                ("prepaid_card", amt("card_amount"), str(f.get("card_bank", "JN Bank")), str(f.get("card_pickup", "")),
                 user.full_name, ""),
                ("jamdex", amt("jd_amount"), str(f.get("jd_provider", "Lynk")), str(f.get("jd_phone", "")), user.full_name, "")]
    except ValueError:
        return RedirectResponse("/wallet?err=Enter valid amounts.", status_code=303)
    others = sum(a for _, a, *_ in legs)
    bank_amt = (bal - others) if f.get("bank_rest") else (amt("bank_amount") if str(f.get("bank_amount", "")).strip() else 0)
    legs.append(("transfer_out", max(bank_amt, 0), str(f.get("bank_bank", "")), str(f.get("bank_account", "")), user.full_name, "To my bank"))
    legs = [leg for leg in legs if leg[1] > 0]
    if not legs:
        return RedirectResponse("/wallet?err=Put an amount next to at least one way to send.", status_code=303)
    if sum(leg[1] for leg in legs) > bal:
        return RedirectResponse("/wallet?err=That adds up to more than your balance.", status_code=303)
    refs = []
    try:
        for kind, a, bank, acct, payee, memo in legs:
            e = walletsvc.send_out(db, w, a, kind, bank.strip()[:80], acct.strip(), payee.strip()[:120], memo.strip()[:120])
            refs.append(e.external_ref)
    except (walletsvc.InsufficientFunds, walletsvc.PaymentFailed) as ex:
        db.rollback()
        return RedirectResponse(f"/wallet?err=Nothing was sent. {ex}", status_code=303)
    audit(db, user, "wallet.split", "wallet", w.id, request=request, parts=len(refs), total_cents=sum(leg[1] for leg in legs))
    db.commit()
    return RedirectResponse(f"/wallet?msg=Done. Sent in {len(refs)} parts: {', '.join(refs)}", status_code=303)


@router.post("/wallet/send", dependencies=[Depends(verify_csrf)])
def wallet_send(request: Request, db: Session = Depends(get_db), user: User = Depends(_client),
                kind: str = Form("transfer_out"), amount: str = Form(...), bank: str = Form(""),
                account: str = Form(""), payee: str = Form(""), memo: str = Form(""),
                pickup_bank: str = Form(""), pickup: str = Form(""), phone: str = Form(""), wallet_provider: str = Form("")):
    w = walletsvc.get_or_create_wallet(db, user)
    if kind not in ("transfer_out", "supplier_payment", "prepaid_card", "jamdex"):
        kind = "transfer_out"
    if kind == "prepaid_card":   # account carries the pickup branch or town
        bank, account = pickup_bank or "JN Bank", pickup
    elif kind == "jamdex":       # account carries the wallet's mobile number
        bank, account = wallet_provider or "Lynk", phone
    try:
        amt = fx.parse_to_jmd_cents(amount)
        e = walletsvc.send_out(db, w, amt, kind, bank.strip()[:80], account.strip(),
                               (payee.strip() or user.full_name)[:120], memo.strip()[:120])
    except (walletsvc.InsufficientFunds, walletsvc.PaymentFailed) as ex:
        db.rollback()
        return RedirectResponse(f"/wallet?err={str(ex)}", status_code=303)
    except ValueError:
        return RedirectResponse("/wallet?err=Enter a valid amount.", status_code=303)
    audit(db, user, "wallet." + kind, "wallet", w.id, request=request, amount_cents=amt, ref=e.external_ref)
    db.commit()
    done = {"prepaid_card": f"Your prepaid card is being loaded. Pick it up at {bank}, {account} from the next business day with "
                            f"your photo ID. Reference {e.external_ref}",
            "jamdex": f"Sent to the JAM-DEX wallet. Reference {e.external_ref}"}.get(kind, f"Sent. Reference {e.external_ref}")
    return RedirectResponse(f"/wallet?msg={done}", status_code=303)


# ------------------------------------------------------------------ Step 3: assistant + officer escalation
def _open_escalation(db: Session, user: User) -> Escalation | None:
    return db.scalar(select(Escalation).where(Escalation.user_id == user.id, Escalation.status != "resolved")
                     .order_by(Escalation.created_at.desc()).limit(1))


@router.get("/assistant")
def assistant_page(request: Request, db: Session = Depends(get_db), user: User = Depends(_client)):
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id).order_by(ChatMessage.created_at)).all()
    faqs = {f["id"]: f for f in get_rules().faqs}
    suggestions = ["Can I really get my money today?", "I don't have collateral. Can DBJ help?",
                   "What help is there for businesses hit by Hurricane Melissa?", "What documents do I need to apply?"]
    return render(request, "client/assistant.html", msgs=msgs, faqs=faqs, escalation=_open_escalation(db, user),
                  suggestions=suggestions)


@router.post("/assistant/ask", dependencies=[Depends(verify_csrf)])
def assistant_ask(request: Request, db: Session = Depends(get_db), user: User = Depends(_client),
                  question: str = Form(...)):
    question = question.strip()[:1000]
    if not question:
        return RedirectResponse("/assistant", status_code=303)
    db.add(ChatMessage(user_id=user.id, role="user", author_id=user.id, content=question))
    esc = _open_escalation(db, user)
    if esc and esc.status == "assigned":
        db.commit()  # an officer has the conversation; they reply from the officer desk
        return RedirectResponse("/assistant#bottom", status_code=303)
    rules = get_rules()
    biz = _business(db, user)
    profile = fitsvc.build_profile(biz, rules) if biz else None
    history = [{"role": m.role, "content": m.content} for m in
               db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id).order_by(ChatMessage.created_at)).all()]
    reply = assistant_svc.answer(question, history[:-1], rules, profile, user.locale)
    db.add(ChatMessage(user_id=user.id, role="assistant", content=reply["text"], sources=reply["sources"]))
    if assistant_svc.wants_human(question) and not esc:
        _escalate(db, user, "Client asked for a person: " + question[:200])
    db.commit()
    return RedirectResponse("/assistant#bottom", status_code=303)


def _escalate(db: Session, user: User, reason: str) -> Escalation:
    esc = Escalation(user_id=user.id, reason=reason)
    db.add(esc)
    db.add(ChatMessage(user_id=user.id, role="system",
                       content="A DBJ facilitation officer has been asked to join this conversation. "
                               "They can see your history, so you don't need to repeat yourself."))
    audit(db, user, "assistant.escalated", "escalation", esc.id)
    return esc


@router.post("/assistant/escalate", dependencies=[Depends(verify_csrf)])
def assistant_escalate(request: Request, db: Session = Depends(get_db), user: User = Depends(_client),
                       reason: str = Form("")):
    if not _open_escalation(db, user):
        _escalate(db, user, reason.strip()[:500] or "Client pressed 'Talk to an officer'.")
        db.commit()
    return RedirectResponse("/assistant#bottom", status_code=303)


# ------------------------------------------------------------------ Privacy (Data Protection Act, 2020)
@router.get("/privacy")
def privacy(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    consents = db.scalars(select(Consent).where(Consent.user_id == user.id).order_by(Consent.granted_at)).all()
    return render(request, "client/privacy.html", consents=consents)


@router.get("/privacy/export")
def privacy_export(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Right of access: everything we hold about the user, as JSON (open format)."""
    biz = _business(db, user)

    def row(o, skip=()):
        return {c.name: (getattr(o, c.name).isoformat() if hasattr(getattr(o, c.name), "isoformat") else getattr(o, c.name))
                for c in o.__table__.columns if c.name not in skip}
    data = {
        "user": row(user, skip=("password_hash",)),
        "business": ({**row(biz, skip=("trn_encrypted", "nin_encrypted", "nids_upload_path")),
                      "trn": decrypt_field(biz.trn_encrypted), "nin": decrypt_field(biz.nin_encrypted)} if biz else None),
        "fit_assessments": [row(f) for f in db.scalars(select(FitAssessment).where(FitAssessment.business_id == (biz.id if biz else "")))],
        "applications": [row(a, skip=("payout_account_encrypted",)) for a in db.scalars(select(Application).where(Application.user_id == user.id))],
        "wallet_entries": [row(e) for e in db.scalars(select(WalletEntry).join(WalletEntry.wallet).where(WalletEntry.wallet.has(user_id=user.id)))],
        "chat_messages": [row(m) for m in db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id))],
        "consents": [row(c) for c in db.scalars(select(Consent).where(Consent.user_id == user.id))],
        "audit_log": [row(a) for a in db.scalars(select(AuditLog).where(AuditLog.actor_id == user.id))],
    }
    audit(db, user, "privacy.exported", "user", user.id, request=request)
    db.commit()
    return Response(json.dumps(data, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=my-dbj-data.json"})


@router.post("/privacy/delete", dependencies=[Depends(verify_csrf)])
def privacy_delete(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user),
                   confirm: str = Form("")):
    """Right to erasure, balanced against lenders' legal record-keeping duties: personal data is
    anonymised; loan and ledger records are kept (without personal identifiers) for the retention period."""
    if confirm.strip().upper() != "DELETE":
        return RedirectResponse("/privacy?err=1", status_code=303)
    biz = _business(db, user)
    if biz:
        biz.name, biz.description, biz.trn_encrypted = "Deleted business", "", None
        biz.nin_encrypted, biz.nids_reference = None, None
        nidssvc.delete_upload(biz)
    for m in db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)):
        db.delete(m)
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id)):
        db.delete(s)
    user.full_name, user.phone = "Deleted user", None
    user.email = f"deleted-{user.id}@invalid"
    user.is_active, user.deleted_at = False, utcnow()
    for c in db.scalars(select(Consent).where(Consent.user_id == user.id, Consent.withdrawn_at.is_(None))):
        c.withdrawn_at = utcnow()
    audit(db, None, "privacy.erased", "user", user.id)
    db.commit()
    resp = RedirectResponse("/?deleted=1", status_code=303)
    resp.delete_cookie("dbj_session")
    return resp

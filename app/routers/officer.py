"""Facilitation officer desk: referred applications, escalated conversations, client view,
programme catalogue, impact figures and (admins) the audit log. Every view of a client's
data is written to the audit log."""
from collections import Counter

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Application, AuditLog, Business, ChatMessage, Escalation, FitAssessment, User, WalletEntry, utcnow
from app.rules.engine import get_rules
from app.security import audit, decrypt_field, mask, require_role, verify_csrf
from app.services import decisioning
from app.services import fit as fitsvc
from app.services import matching
from app.web import render

router = APIRouter(prefix="/officer", include_in_schema=False)
officer_only = require_role("officer", "admin")


@router.get("")
def desk(request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only)):
    referred = db.scalars(select(Application).where(Application.status == "referred")
                          .order_by(Application.decision_due_at.is_(None), Application.decision_due_at, Application.created_at)).all()
    escalations = db.scalars(select(Escalation).where(Escalation.status != "resolved").order_by(Escalation.created_at)).all()
    recent = db.scalars(select(Application).order_by(Application.created_at.desc()).limit(15)).all()
    users = {u.id: u for u in db.scalars(select(User))}
    apps = db.scalars(select(Application)).all()
    disbursed = [a for a in apps if a.status == "disbursed"]
    same_day = [a for a in disbursed if a.disbursed_at and a.created_at and
                (a.disbursed_at - a.created_at).total_seconds() < 24 * 3600]
    businesses = db.scalars(select(Business)).all()
    stats = {
        "clients": db.scalar(select(func.count()).select_from(User).where(User.role == "client", User.is_active)),
        "applications": len(apps),
        "disbursed_count": len(disbursed),
        "disbursed_cents": sum(a.amount_cents for a in disbursed),
        "same_day_pct": round(100 * len(same_day) / len(disbursed)) if disbursed else 0,
        "auto_pct": round(100 * sum(1 for a in disbursed if a.decided_by == "system") / len(disbursed)) if disbursed else 0,
        "women_owned": sum(1 for b in businesses if b.women_owned),
        "hurricane": sum(1 for b in businesses if b.hurricane_affected),
        "by_parish": Counter(b.parish for b in businesses).most_common(5),
        "by_programme": Counter(a.programme_name for a in disbursed).most_common(5),
    }
    return render(request, "officer/desk.html", referred=referred, escalations=escalations, recent=recent,
                  users=users, stats=stats, now=utcnow())


@router.get("/applications/{app_id}")
def app_detail(app_id: str, request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only)):
    app = db.get(Application, app_id)
    if not app:
        raise HTTPException(404, "Application not found.")
    client = db.get(User, app.user_id)
    biz = db.get(Business, app.business_id)
    rules = get_rules()
    profile = fitsvc.build_profile(biz, rules)
    fit = fitsvc.assess(profile, rules)
    alternatives = [m for m in matching.match(profile, rules) if m["status"] != "not_eligible" and m["id"] != app.programme_id][:4]
    audit(db, officer, "officer.viewed_application", "application", app.id, request=request)
    db.commit()
    return render(request, "officer/application.html", app=app, client=client, biz=biz, fit=fit, profile=profile,
                  trn_masked=mask(decrypt_field(biz.trn_encrypted)), alternatives=alternatives)


@router.post("/applications/{app_id}/decision", dependencies=[Depends(verify_csrf)])
def decide(app_id: str, request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only),
           decision: str = Form(...), reason: str = Form("")):
    app = db.get(Application, app_id)
    if not app or app.status != "referred":
        raise HTTPException(400, "Only referred applications can be decided here.")
    reason = reason.strip()
    if decision == "approve":
        decisioning.approve(db, app, db.get(User, app.user_id), decided_by=officer.id,
                            reason=reason or "Approved by facilitation officer.")
    elif decision == "decline":
        if len(reason) < 10:
            raise HTTPException(400, "Give the client a clear reason (at least 10 characters) when declining.")
        decisioning.decline(db, app, officer, reason)
    else:
        raise HTTPException(400, "Unknown decision.")
    db.add(ChatMessage(user_id=app.user_id, role="officer", author_id=officer.id,
                       content=f"Update on {app.reference} ({app.programme_name}): {app.status.upper()}. {app.decision_reason}"))
    db.commit()
    return RedirectResponse(f"/officer/applications/{app.id}", status_code=303)


@router.get("/escalations/{esc_id}")
def escalation(esc_id: str, request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only)):
    esc = db.get(Escalation, esc_id)
    if not esc:
        raise HTTPException(404, "Conversation not found.")
    client = db.get(User, esc.user_id)
    biz = db.scalar(select(Business).where(Business.owner_id == client.id))
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.user_id == client.id).order_by(ChatMessage.created_at)).all()
    fit = None
    if biz:
        fit = fitsvc.assess(fitsvc.build_profile(biz, get_rules()), get_rules())
    audit(db, officer, "officer.viewed_conversation", "escalation", esc.id, request=request)
    db.commit()
    return render(request, "officer/escalation.html", esc=esc, client=client, biz=biz, msgs=msgs, fit=fit)


@router.post("/escalations/{esc_id}", dependencies=[Depends(verify_csrf)])
def escalation_action(esc_id: str, request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only),
                      action: str = Form(...), message: str = Form("")):
    esc = db.get(Escalation, esc_id)
    if not esc:
        raise HTTPException(404, "Conversation not found.")
    if action in ("reply", "take"):
        if esc.status == "open":
            esc.status, esc.assigned_officer_id = "assigned", officer.id
            db.add(ChatMessage(user_id=esc.user_id, role="system",
                               content=f"{officer.full_name}, DBJ facilitation officer, has joined the conversation."))
        if message.strip():
            db.add(ChatMessage(user_id=esc.user_id, role="officer", author_id=officer.id, content=message.strip()[:4000]))
    elif action == "resolve":
        esc.status, esc.resolved_at = "resolved", utcnow()
        db.add(ChatMessage(user_id=esc.user_id, role="system",
                           content="The officer has closed this conversation. The assistant is back to help, and you can ask for an officer again anytime."))
    audit(db, officer, f"escalation.{action}", "escalation", esc.id, request=request)
    db.commit()
    return RedirectResponse(f"/officer/escalations/{esc.id}#bottom", status_code=303)


@router.get("/clients/{user_id}")
def client_view(user_id: str, request: Request, db: Session = Depends(get_db), officer: User = Depends(officer_only)):
    client = db.get(User, user_id)
    if not client or client.role != "client":
        raise HTTPException(404, "Client not found.")
    biz = db.scalar(select(Business).where(Business.owner_id == client.id))
    apps = db.scalars(select(Application).where(Application.user_id == client.id).order_by(Application.created_at.desc())).all()
    fits = db.scalars(select(FitAssessment).where(FitAssessment.business_id == (biz.id if biz else "")).order_by(FitAssessment.created_at.desc())).all()
    audit(db, officer, "officer.viewed_client", "user", client.id, request=request)
    db.commit()
    return render(request, "officer/client.html", client=client, biz=biz, apps=apps, fits=fits,
                  trn_masked=mask(decrypt_field(biz.trn_encrypted)) if biz else "")


@router.get("/programmes")
def programmes(request: Request, officer: User = Depends(officer_only)):
    rules = get_rules()
    return render(request, "officer/programmes.html", programmes=rules.programmes, version=rules.version)


@router.get("/audit")
def audit_log(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_role("admin"))):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(300)).all()
    users = {u.id: u for u in db.scalars(select(User))}
    return render(request, "officer/audit.html", rows=rows, users=users)

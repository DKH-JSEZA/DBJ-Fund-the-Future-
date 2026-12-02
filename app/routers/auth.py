from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.config import get_settings
from app.models import Consent, User, utcnow
from app.rules.engine import get_rules
from app.security import (SESSION_COOKIE, _aware, audit, create_session, current_user_optional, destroy_session,
                          find_user_by_email, hash_password, password_problems, set_session_cookie, verify_csrf,
                          verify_password)
from app.services import guest
from app.services.wallet import get_or_create_wallet
from app.web import locale_for, render

router = APIRouter(include_in_schema=False)
PRIVACY_POLICY_VERSION = "2026-12"


def _safe_next(nxt: str | None) -> str:
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") else "/business"


def _purpose(key: str | None) -> str:
    """A funding purpose picked from a home-page tile, carried into the Fit form."""
    return key if key and key in get_rules().reference["purposes"] else ""


@router.get("/register")
def register_form(request: Request):
    nxt = request.query_params.get("next")
    return render(request, "auth/register.html", errors=[], has_guest=bool(guest.unpack(request.cookies.get(guest.COOKIE))),
                  form={"for": _purpose(request.query_params.get("for")), "next": _safe_next(nxt) if nxt else ""})


@router.post("/register")
def register(request: Request, db: Session = Depends(get_db),
             full_name: str = Form(...), email: str = Form(...), phone: str = Form(""),
             password: str = Form(...), consent_account: bool = Form(False),
             consent_share: bool = Form(False), for_purpose: str = Form("", alias="for"),
             next: str = Form("")):
    errors = password_problems(password)
    email_n = email.strip().lower()
    if "@" not in email_n or len(email_n) > 254:
        errors.append("Enter a valid email address.")
    if len(full_name.strip()) < 3:
        errors.append("Enter your full name.")
    if not consent_account:
        errors.append("Please agree to the privacy notice so we can create your account.")
    if find_user_by_email(db, email_n):
        errors.append("An account with that email already exists. Try logging in.")
    if errors:
        return render(request, "auth/register.html", status_code=400, errors=errors,
                      has_guest=bool(guest.unpack(request.cookies.get(guest.COOKIE))),
                      form={"full_name": full_name, "email": email, "phone": phone, "for": _purpose(for_purpose),
                            "next": _safe_next(next) if next else ""})
    user = User(full_name=full_name.strip(), email=email_n, phone=phone.strip() or None,
                password_hash=hash_password(password), locale=locale_for(request))
    db.add(user)
    db.flush()
    db.add(Consent(user_id=user.id, purpose="account", policy_version=PRIVACY_POLICY_VERSION))
    if consent_share:
        db.add(Consent(user_id=user.id, purpose="share_with_lenders", policy_version=PRIVACY_POLICY_VERSION))
    get_or_create_wallet(db, user)
    audit(db, user, "user.registered", "user", user.id, request=request)
    db.commit()
    token = create_session(db, user, request)
    pick = _purpose(for_purpose)
    from app.routers.client import import_guest_fit
    carried = import_guest_fit(db, user, request)
    if carried:
        dest = _safe_next(next) if next else "/matches"
    else:
        dest = f"/business?for={pick}" if pick else "/business"
    resp = RedirectResponse(dest, status_code=303)
    set_session_cookie(resp, token)
    if carried:
        resp.delete_cookie(guest.COOKIE)
    return resp


@router.get("/login")
def login_form(request: Request, next: str | None = None):
    return render(request, "auth/login.html", next=next, error=None)


@router.post("/login")
def login(request: Request, db: Session = Depends(get_db), email: str = Form(...), password: str = Form(...),
          next: str | None = Form(None)):
    s = get_settings()
    user = find_user_by_email(db, email)
    generic = "That email and password don't match. Please try again."
    if user and user.locked_until and _aware(user.locked_until) > utcnow():
        return render(request, "auth/login.html", status_code=429, next=next,
                      error=f"Too many attempts. Try again in {s.login_lockout_minutes} minutes or reset your password.")
    if not user or not user.is_active or user.deleted_at or not verify_password(user.password_hash, password):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= s.login_max_attempts:
                user.locked_until = utcnow() + timedelta(minutes=s.login_lockout_minutes)
                user.failed_logins = 0
            audit(db, None, "auth.failed_login", "user", user.id, request=request)
            db.commit()
        return render(request, "auth/login.html", status_code=401, next=next, error=generic)
    user.failed_logins = 0
    user.locked_until = None
    audit(db, user, "auth.login", "user", user.id, request=request)
    db.commit()
    token = create_session(db, user, request)
    from app.routers.client import import_guest_fit
    carried = import_guest_fit(db, user, request)
    dest = "/officer" if user.role in ("officer", "admin") else _safe_next(next)
    resp = RedirectResponse(dest, status_code=303)
    set_session_cookie(resp, token)
    if carried or request.cookies.get(guest.COOKIE):
        resp.delete_cookie(guest.COOKIE)
    return resp


@router.post("/logout", dependencies=[Depends(verify_csrf)])
def logout(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user_optional)):
    destroy_session(db, request.cookies.get(SESSION_COOKIE))
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp

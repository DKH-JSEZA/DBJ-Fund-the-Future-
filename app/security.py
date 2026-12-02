"""Authentication, sessions, CSRF, field encryption and audit logging.

Design notes for DBJ IT
- Passwords: Argon2id (argon2-cffi defaults, OWASP-recommended).
- Sessions: random 256-bit token in an HttpOnly, SameSite=Lax cookie (Secure in production).
  Only the SHA-256 of the token is stored, so a database leak does not leak live sessions.
- CSRF: per-session synchroniser token, required on every state-changing form/API call.
- Field encryption: Fernet (AES-128-CBC + HMAC-SHA256) for TRN and bank account numbers.
  Swap for a KMS/HSM-backed key in production (see docs/HANDOVER.md).
- Audit: every officer view of client data, every decision and every money movement is logged.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AuditLog, User, UserSession, utcnow

SESSION_COOKIE = "dbj_session"
_ph = PasswordHasher()


# ---------- passwords ----------
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < 10:
        problems.append("Use at least 10 characters.")
    if password.lower() == password or password.upper() == password:
        problems.append("Mix upper and lower case letters.")
    if not any(c.isdigit() for c in password):
        problems.append("Include at least one number.")
    return problems


# ---------- field encryption ----------
def _fernet() -> Fernet:
    key = get_settings().data_encryption_key
    if not key:
        # Development fallback: derive a stable key from SECRET_KEY. Production refuses to start without one.
        import base64
        key = base64.urlsafe_b64encode(hashlib.sha256(get_settings().secret_key.encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt_field(value: str | None) -> str | None:
    if not value:
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt_field(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def mask(value: str | None, keep: int = 3) -> str:
    if not value:
        return ""
    return "•" * max(0, len(value) - keep) + value[-keep:]


# ---------- sessions ----------
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, request: Request) -> str:
    token = secrets.token_urlsafe(32)
    db.add(UserSession(
        id=_hash_token(token),
        user_id=user.id,
        csrf_token=secrets.token_urlsafe(24),
        expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
        ip=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:255],
    ))
    db.commit()
    return token


def destroy_session(db: Session, token: str | None) -> None:
    if token:
        s = db.get(UserSession, _hash_token(token))
        if s:
            db.delete(s)
            db.commit()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def load_session(db: Session, request: Request) -> UserSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    s = db.get(UserSession, _hash_token(token))
    if not s or _aware(s.expires_at) < utcnow():
        return None
    return s


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token,
        httponly=True, samesite="lax",
        secure=get_settings().is_production,
        max_age=get_settings().session_hours * 3600,
    )


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---------- dependencies ----------
class LoginRequired(Exception):
    """Raised for unauthenticated page requests; turned into a redirect to /login."""


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    s = load_session(db, request)
    if not s:
        return None
    user = db.get(User, s.user_id)
    if not user or not user.is_active or user.deleted_at:
        return None
    request.state.csrf_token = s.csrf_token
    request.state.user = user
    return user


def current_user(user: User | None = Depends(current_user_optional)) -> User:
    if not user:
        raise LoginRequired()
    return user


def require_role(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have access to this page.")
        return user
    return dep


async def verify_csrf(request: Request, db: Session = Depends(get_db)) -> None:
    """Checks the CSRF token on unsafe methods. Accepts a form field or X-CSRF-Token header."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    s = load_session(db, request)
    if not s:
        return  # unauthenticated forms (login/register) are covered by SameSite cookies + no session to ride
    sent = request.headers.get("x-csrf-token")
    if not sent:
        form = await request.form()
        sent = form.get("csrf_token")
    if not sent or not hmac.compare_digest(str(sent), s.csrf_token):
        raise HTTPException(status_code=403, detail="Your session form expired. Please go back and try again.")


# ---------- audit ----------
def audit(db: Session, actor: User | None, action: str, target_type: str | None = None,
          target_id: str | None = None, request: Request | None = None, **detail) -> None:
    db.add(AuditLog(
        actor_id=actor.id if actor else None, action=action,
        target_type=target_type, target_id=target_id,
        detail=detail, ip=client_ip(request) if request else None,
    ))


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))

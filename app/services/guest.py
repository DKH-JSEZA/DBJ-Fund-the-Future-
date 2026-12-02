"""Guest fit check: answers kept in a signed cookie until the person creates an account.

No database rows are written for guests. The cookie holds only the Fit form answers (never TRN, National ID
or uploads), signed with the app secret so it cannot be tampered with, and expires after two days.
"""
import base64
import hashlib
import hmac
import json

from app.config import get_settings

COOKIE = "dbj_guest_fit"
MAX_AGE = 2 * 24 * 3600
SKIP = {"csrf_token", "trn", "nin", "nids_card"}


def _sig(raw: bytes) -> str:
    return hmac.new(get_settings().secret_key.encode(), raw, hashlib.sha256).hexdigest()[:32]


def pack(form) -> str:
    items = [(k, v) for k, v in form.multi_items() if k not in SKIP and isinstance(v, str)]
    raw = json.dumps(items, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode() + "." + _sig(raw)


def unpack(value: str | None) -> list[tuple[str, str]] | None:
    if not value or "." not in value:
        return None
    body, sig = value.rsplit(".", 1)
    try:
        raw = base64.urlsafe_b64decode(body.encode())
    except Exception:
        return None
    if not hmac.compare_digest(sig, _sig(raw)):
        return None
    try:
        return [(str(k), str(v)) for k, v in json.loads(raw)]
    except Exception:
        return None


def set_cookie(resp, value: str) -> None:
    resp.set_cookie(COOKIE, value, max_age=MAX_AGE, httponly=True, samesite="lax",
                    secure=get_settings().is_production)

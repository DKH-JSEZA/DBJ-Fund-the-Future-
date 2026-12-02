"""Template rendering helpers shared by routers."""
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.i18n import LOCALES, translator
from app.integrations.registry import using_mocks
from app.rules.engine import get_rules
from app.services import fx
from app.services.money import fmt

_LOGO = Path(__file__).parent / "static" / "img" / "logo.png"  # drop DBJ's official logo here
# Optional photos DBJ holds the rights to (see app/static/img/photos/README.md). Illustrations are used otherwise.
_PHOTOS = Path(__file__).parent / "static" / "img" / "photos"
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["money"] = fmt
templates.env.filters["money_short"] = lambda c: fmt(c, short=True)
templates.env.filters["jmd"] = lambda v: fmt(int(round((v or 0) * 100)))
# A JMD amount as a plain number in the chosen currency, for pre-filling inputs.
templates.env.filters["in_cur"] = lambda v: f"{fx.from_jmd(v or 0):,.0f}" if v else ""
templates.env.filters["jmd_short"] = lambda v: fmt(int(round((v or 0) * 100)), short=True)
_TZ = ZoneInfo(get_settings().timezone)


def _local(d):
    if not d:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(_TZ).strftime("%d %b %Y, %I:%M %p")


templates.env.filters["dt"] = _local


def _greeting() -> str:
    from datetime import datetime
    h = datetime.now(_TZ).hour
    return "greet_morning" if h < 12 else "greet_afternoon" if h < 17 else "greet_evening"


def _journey(user) -> dict | None:
    """Which steps of the client journey are done, for the step tracker at the top of every page."""
    if not user or user.role != "client":
        return None
    from sqlalchemy import func, select
    from app.db import SessionLocal
    from app.models import Application, Business, ChatMessage
    with SessionLocal() as db:
        biz = db.scalar(select(Business.id).where(Business.owner_id == user.id))
        apps = db.scalar(select(func.count()).select_from(Application).where(Application.user_id == user.id)) or 0
        paid = db.scalar(select(func.count()).select_from(Application).where(
            Application.user_id == user.id, Application.status == "disbursed")) or 0
        asked = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.user_id == user.id)) or 0
    return {"fit": bool(biz), "matches": bool(biz), "ask": asked > 0, "apply": apps > 0, "wallet": paid > 0}


def locale_for(request: Request) -> str:
    user = getattr(request.state, "user", None)
    if user:
        return user.locale
    code = request.cookies.get("lang", "en")
    return code if code in LOCALES else "en"


def _whatsapp_url(text: str) -> str:
    """wa.me link to the Fund Finder WhatsApp line (WHATSAPP_NUMBER). Without a number WhatsApp asks who to send to."""
    import re
    from urllib.parse import quote
    digits = re.sub(r"\D", "", get_settings().whatsapp_number or "")
    return f"https://wa.me/{digits}?text={quote(text)}" if digits else f"https://wa.me/?text={quote(text)}"


def render(request: Request, name: str, status_code: int = 200, **ctx):
    loc = locale_for(request)
    rules = get_rules()
    base = {
        "request": request,
        "user": getattr(request.state, "user", None),
        "csrf_token": getattr(request.state, "csrf_token", ""),
        "t": translator(loc),
        "locale": loc,
        "theme": "dark" if request.cookies.get("theme") == "dark" else "light",
        "locales": LOCALES,
        "ref": rules.reference,
        "mock_mode": using_mocks(),
        "has_logo": _LOGO.exists(),
        "photos": {k: (_PHOTOS / f"{k}.jpg").exists() for k in ("hero", "owner", "rebuild", "support", "fisher", "market", "vendor", "butcher")},
        "maps_key": get_settings().google_maps_api_key,
        "whatsapp_url": _whatsapp_url(translator(loc)("wa_text")),
        "greeting": _greeting(),
        "journey_done": _journey(getattr(request.state, "user", None)),
        "currency": fx.current(),
        "currencies": fx.config()["currencies"],
        "cur_symbol": fx.symbol(),
        "fx_line": fx.rate_line(),
        "fx_from_jmd_rate": fx.from_jmd(1.0),
        "fx_notes": fx.rates().notes,
    }
    base.update(ctx)
    return templates.TemplateResponse(request, name, base, status_code=status_code)

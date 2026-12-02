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
from app.services.money import fmt

_LOGO = Path(__file__).parent / "static" / "img" / "logo.png"  # drop DBJ's official logo here
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["money"] = fmt
templates.env.filters["money_short"] = lambda c: fmt(c, short=True)
templates.env.filters["jmd"] = lambda v: fmt(int(round((v or 0) * 100)))
templates.env.filters["jmd_short"] = lambda v: fmt(int(round((v or 0) * 100)), short=True)
_TZ = ZoneInfo(get_settings().timezone)


def _local(d):
    if not d:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(_TZ).strftime("%d %b %Y, %I:%M %p")


templates.env.filters["dt"] = _local


def locale_for(request: Request) -> str:
    user = getattr(request.state, "user", None)
    if user:
        return user.locale
    code = request.cookies.get("lang", "en")
    return code if code in LOCALES else "en"


def render(request: Request, name: str, status_code: int = 200, **ctx):
    loc = locale_for(request)
    rules = get_rules()
    base = {
        "request": request,
        "user": getattr(request.state, "user", None),
        "csrf_token": getattr(request.state, "csrf_token", ""),
        "t": translator(loc),
        "locale": loc,
        "locales": LOCALES,
        "ref": rules.reference,
        "mock_mode": using_mocks(),
        "has_logo": _LOGO.exists(),
    }
    base.update(ctx)
    return templates.TemplateResponse(request, name, base, status_code=status_code)

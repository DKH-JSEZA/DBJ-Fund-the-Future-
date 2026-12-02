from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.i18n import LOCALES
from app.models import User
from app.security import current_user_optional
from app.services import fx
from app.db import get_db
from app.web import render

router = APIRouter(include_in_schema=False)


@router.get("/")
def home(request: Request, user: User | None = Depends(current_user_optional)):
    if user and user.role in ("officer", "admin"):
        return RedirectResponse("/officer", status_code=303)
    return render(request, "home.html")


@router.get("/currency/{code}")
def set_currency(code: str, request: Request):
    back = request.headers.get("referer") or "/"
    if not back.startswith(str(request.base_url)):
        back = "/"
    resp = RedirectResponse(back, status_code=303)
    resp.set_cookie("cur", fx.valid(code), max_age=31536000, samesite="lax")
    return resp


@router.get("/theme/{mode}")
def set_theme(mode: str, request: Request):
    """Light or dark (dark blue) look. A cookie, so the page never flashes the wrong colours."""
    back = request.headers.get("referer") or "/"
    if not back.startswith(str(request.base_url)):
        back = "/"
    resp = RedirectResponse(back, status_code=303)
    resp.set_cookie("theme", "dark" if mode == "dark" else "light", max_age=31536000, samesite="lax")
    return resp


@router.get("/lang/{code}")
def set_language(code: str, request: Request, user: User | None = Depends(current_user_optional), db=Depends(get_db)):
    code = code if code in LOCALES else "en"
    back = request.headers.get("referer") or "/"
    if not back.startswith(str(request.base_url)):
        back = "/"
    resp = RedirectResponse(back, status_code=303)
    resp.set_cookie("lang", code, max_age=31536000, samesite="lax")
    if user:
        user.locale = code
        db.merge(user)
        db.commit()
    return resp

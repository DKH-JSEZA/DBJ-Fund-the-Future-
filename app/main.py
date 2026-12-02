"""Application entry point: `uvicorn app.main:app`."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services import fx
from app.config import get_settings
from app.routers import api, auth, client, officer, pages, whatsapp
from app.rules.engine import get_rules
from app.security import LoginRequired
from app.web import render

logging.basicConfig(level=logging.INFO)
settings = get_settings()
get_rules()  # fail fast if the rule pack is invalid

app = FastAPI(
    title="DBJ Finance Finder",
    description="One-day path from fit check to funded wallet for Jamaican MSMEs. "
                "Open JSON API for partner lenders and agencies.",
    version="0.1.0",
    docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    fx.use(request.cookies.get("cur"))  # the person's chosen display currency, for this request
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # geolocation=(self) lets people tap "use my location" on the Fit form; nothing else may ask for it
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    if not request.url.path.startswith("/api/docs"):
        maps = bool(settings.google_maps_api_key)
        g_script = " https://maps.googleapis.com" if maps else ""
        g_img = " https://*.googleapis.com https://*.gstatic.com https://*.google.com" if maps else ""
        g_style = " https://fonts.googleapis.com" if maps else ""
        g_font = " https://fonts.gstatic.com" if maps else ""
        g_connect = " https://maps.googleapis.com https://places.googleapis.com" if maps else ""
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; img-src 'self' data: blob:{g_img}; style-src 'self' 'unsafe-inline'{g_style}; "
            f"font-src 'self'{g_font}; script-src 'self'{g_script}; connect-src 'self'{g_connect}; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'self'")
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    if request.url.path.startswith(("/wallet", "/officer", "/api/v1/me", "/privacy")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(LoginRequired)
async def login_required(request: Request, exc: LoginRequired):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Not authenticated"}, status_code=401)
    return RedirectResponse(f"/login?next={request.url.path}", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return render(request, "error.html", status_code=exc.status_code, status=exc.status_code, detail=exc.detail)


app.mount("/static", StaticFiles(directory="app/static"), name="static")
for r in (pages.router, auth.router, client.router, officer.router, api.router, whatsapp.router):
    app.include_router(r)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "rules_version": get_rules().version}

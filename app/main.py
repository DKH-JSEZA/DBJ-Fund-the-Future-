"""Application entry point: `uvicorn app.main:app`."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.routers import api, auth, client, officer, pages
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
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not request.url.path.startswith("/api/docs"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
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
for r in (pages.router, auth.router, client.router, officer.router, api.router):
    app.include_router(r)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "rules_version": get_rules().version}

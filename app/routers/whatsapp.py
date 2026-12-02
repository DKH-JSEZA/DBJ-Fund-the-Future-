"""WhatsApp Business Cloud API webhook (Meta). Set the callback URL to https://<your site>/webhooks/whatsapp."""
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from app.config import get_settings
from app.services import whatsapp

router = APIRouter(tags=["whatsapp"])


@router.get("/webhooks/whatsapp", include_in_schema=False)
def verify(request: Request):
    q = request.query_params
    token = get_settings().whatsapp_verify_token
    if q.get("hub.mode") == "subscribe" and token and q.get("hub.verify_token") == token:
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403, "Verification failed")


@router.post("/webhooks/whatsapp", include_in_schema=False)
async def incoming(request: Request):
    body = await request.body()
    if not whatsapp.signature_ok(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(403, "Bad signature")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    return {"answered": whatsapp.handle(payload)}

"""Fund Finder on WhatsApp: the same FAQ-grounded assistant as the web chat, over the WhatsApp Business Cloud API.

Meta calls POST /webhooks/whatsapp with each incoming message. We answer from the DBJ and partner FAQs
(config/countries/<code>/faqs.yaml) and reply through the Graph API. Nothing the person types is stored:
only the message id and the FAQ ids used are logged. Without WHATSAPP_TOKEN the reply is logged, not sent.
"""
import hashlib
import hmac
import logging
import re

import httpx

from app.config import get_settings
from app.rules.engine import get_rules
from app.services import assistant

log = logging.getLogger(__name__)
GRAPH = "https://graph.facebook.com/v21.0"
GREETING = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|wah gwaan|wha gwaan|yow|bless)\b", re.I)
WELCOME = ("Hi! I'm the DBJ Fund Finder. Ask me about loans, grants, guarantees or how to apply, for example: "
           "\"What help is there after Hurricane Melissa?\" or \"I don't have collateral. Can I still borrow?\"\n\n"
           "Type PERSON at any time to talk to a Fund Finder officer.")
HANDOFF = ("Thanks. A Fund Finder officer will reply to you here during business hours (Monday to Friday, "
           "8:30 AM to 5 PM). You can also check what you qualify for online in about 3 minutes.")


def signature_ok(body: bytes, header: str | None) -> bool:
    """Checks Meta's X-Hub-Signature-256. Required whenever WHATSAPP_APP_SECRET is set (always, in production)."""
    secret = get_settings().whatsapp_app_secret
    if not secret:
        return not get_settings().is_production
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(header) and hmac.compare_digest(expected, header)


def reply_for(text: str) -> tuple[str, list[str]]:
    text = (text or "").strip()[:1000]
    if not text or (GREETING.match(text) and len(text.split()) <= 3):
        return WELCOME, []
    if text.upper() in ("PERSON", "AGENT", "OFFICER") or assistant.wants_human(text):
        return HANDOFF, []
    rules = get_rules()
    out = assistant.answer(text, [], rules, None)
    body = out["text"].replace('Press "Talk to an officer" below.', "Type PERSON and an officer will reply here.")
    faqs = {f["id"]: f for f in rules.faqs}
    src = [faqs[i] for i in out.get("sources", []) if i in faqs]
    if src and src[0].get("source", "").startswith("http"):
        body += f"\n\nSource: {src[0].get('institution', '')}, {src[0]['source']}"
    return body[:4000], out.get("sources", [])


def send_text(to: str, body: str) -> bool:
    s = get_settings()
    if not (s.whatsapp_token and s.whatsapp_phone_number_id):
        log.info("WhatsApp reply not sent (no WHATSAPP_TOKEN): %d chars", len(body))
        return False
    r = httpx.post(f"{GRAPH}/{s.whatsapp_phone_number_id}/messages", timeout=10,
                   headers={"Authorization": f"Bearer {s.whatsapp_token}"},
                   json={"messaging_product": "whatsapp", "to": to, "type": "text",
                         "text": {"preview_url": False, "body": body}})
    if r.status_code >= 300:
        log.warning("WhatsApp send failed: HTTP %s", r.status_code)
    return r.status_code < 300


def handle(payload: dict) -> int:
    """Answers every text message in a webhook payload. Returns how many were answered."""
    n = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []) or []:
                sender = msg.get("from", "")
                if msg.get("type") == "text":
                    body, used = reply_for(msg.get("text", {}).get("body", ""))
                else:
                    body, used = "Please send your question as a text message.", []
                send_text(sender, body)
                log.info("WhatsApp message %s answered (faqs: %s)", msg.get("id", "?"), ",".join(used) or "-")
                n += 1
    return n

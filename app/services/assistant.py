"""Step 3 - Fielding questions.

An assistant grounded ONLY in the DBJ / partner FAQ knowledge base (config/countries/<code>/faqs.yaml).
- With ANTHROPIC_API_KEY set, Claude writes a plain-language answer from the FAQ entries and cites them.
- Without a key (or if the API is unavailable), it falls back to returning the best-matching FAQ answers.
- Privacy: only non-identifying profile facts (sector, size, parish, needs) are sent to the model.
  Names, emails, TRNs and account numbers are never sent.
- Escalation: the client can ask for a person at any time; the conversation is handed to a
  facilitation officer with full history.
"""
import logging
import math
import re
from collections import Counter

from app.config import get_settings
from app.rules.engine import RulePack

log = logging.getLogger(__name__)

ESCALATION_HINTS = re.compile(
    r"\b(human|person|officer|agent|someone|speak to|talk to|call me|representative|complain|complaint)\b", re.I)
_WORD = re.compile(r"[a-zà-ÿ0-9$]+", re.I)
_STOP = set("the a an and or of to for in on is are my i me do does can what how with be it at by from this that you your".split())

LANG_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "ht": "Haitian Kreyòl"}


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text) if t.lower() not in _STOP]


def retrieve(question: str, rules: RulePack, k: int = 3) -> list[dict]:
    """Small TF-IDF retriever: good enough for a few hundred FAQ entries, no extra infra."""
    docs = rules.faqs
    toks = [_tokens(d["q"] + " " + d["q"] + " " + d["a"]) for d in docs]
    df = Counter(t for ts in toks for t in set(ts))
    n = len(docs)
    q = _tokens(question)
    scored = []
    for d, ts in zip(docs, toks):
        tf = Counter(ts)
        s = sum((tf[t] / len(ts)) * math.log(1 + n / df[t]) for t in q if t in tf)
        scored.append((s, d))
    scored.sort(key=lambda x: -x[0])
    return [d for s, d in scored[:k] if s > 0]


def wants_human(text: str) -> bool:
    return bool(ESCALATION_HINTS.search(text))


SYSTEM_PROMPT = """You are the DBJ Financing Assistant, helping owners of micro, small and medium businesses in Jamaica \
find and understand development financing. Many users are first-time borrowers, so write in plain, warm, \
everyday language. Keep answers short (under 150 words) and practical.

Answer only from the knowledge base below. Cite each entry you use with its id in square brackets, \
for example [orbit-what]. If the knowledge base does not answer the question, say so plainly and offer \
to connect the client with a facilitation officer; never invent rates, amounts, deadlines or eligibility rules. \
Do not give legal or tax advice beyond what the knowledge base says. Never ask for passwords, PINs or full \
account numbers.

<knowledge_base>
{kb}
</knowledge_base>"""


def _kb_text(rules: RulePack) -> str:
    return "\n\n".join(f"[{f['id']}] ({f['institution']}) Q: {f['q']}\nA: {f['a'].strip()}" for f in rules.faqs)


def _profile_note(profile: dict | None, locale: str) -> str:
    parts = [f"Reply in {LANG_NAMES.get(locale, 'English')}."]
    if profile:
        parts.append(
            "Non-identifying context about this client: "
            f"sector={profile['sector']}, size={profile['size_class']}, parish={profile['parish']}, "
            f"years_operating={profile['years_operating']:g}, hurricane_affected={profile['hurricane_affected']}, "
            f"funding_purposes={','.join(profile.get('funding_purposes') or [profile['funding_purpose']])}, funding_need_jmd={profile['funding_need']:,.0f}.")
    return " ".join(parts)


def answer(question: str, history: list[dict], rules: RulePack, profile: dict | None, locale: str = "en") -> dict:
    """Returns {"text": str, "sources": [faq ids], "mode": "ai" | "faq"}."""
    hits = retrieve(question, rules)
    settings = get_settings()
    if settings.anthropic_api_key:
        try:
            return _ask_claude(question, history, rules, profile, locale)
        except Exception as e:  # network, rate limit, refusal: fall back to the FAQ answer
            log.warning("Assistant API unavailable, using FAQ fallback: %s", type(e).__name__)
    if not hits:
        return {"text": "I couldn't find that in the DBJ and partner FAQs. Would you like me to connect you with a "
                        "facilitation officer? Press \"Talk to an officer\" below.", "sources": [], "mode": "faq"}
    top = hits[0]
    text = top["a"].strip()
    if len(hits) > 1:
        text += "\n\nRelated: " + "; ".join(h["q"] for h in hits[1:])
    return {"text": text, "sources": [h["id"] for h in hits[:1]], "mode": "faq"}


def _ask_claude(question, history, rules, profile, locale) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=get_settings().anthropic_api_key, timeout=30, max_retries=1)
    messages = [{"role": m["role"], "content": m["content"]} for m in history[-8:] if m["role"] in ("user", "assistant")]
    # The API needs strictly alternating turns starting with the user.
    cleaned: list[dict] = []
    for m in messages:
        if cleaned and cleaned[-1]["role"] == m["role"]:
            cleaned[-1]["content"] += "\n" + m["content"]
        else:
            cleaned.append(m)
    while cleaned and cleaned[0]["role"] != "user":
        cleaned.pop(0)
    cleaned.append({"role": "user", "content": f"{_profile_note(profile, locale)}\n\nQuestion: {question}"})
    if len(cleaned) > 1 and cleaned[-2]["role"] == "user":
        cleaned[-2:] = [{"role": "user", "content": cleaned[-2]["content"] + "\n" + cleaned[-1]["content"]}]

    response = client.beta.messages.create(
        model=get_settings().assistant_model,
        max_tokens=2000,
        system=[{"type": "text", "text": SYSTEM_PROMPT.format(kb=_kb_text(rules)),
                 "cache_control": {"type": "ephemeral"}}],  # the KB is stable, so cache it
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=cleaned,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("refusal")
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    ids = {f["id"] for f in rules.faqs}
    sources = [s for s in dict.fromkeys(re.findall(r"\[([a-z0-9\-]+)\]", text)) if s in ids]
    return {"text": text, "sources": sources, "mode": "ai"}

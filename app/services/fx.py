"""Currencies and exchange rates.

USD is the base currency for rates; amounts are stored in Jamaican-dollar cents, because loans,
grants and the wallet are in JMD. People can choose to see and type amounts in USD, JMD, XCD, TTD or GBP.

Rates come from the Bank of Jamaica (BOJ) daily counter rates (FX_PROVIDER=boj), cached in memory,
with the dated snapshot in config/countries/jm/fx.yaml as the fallback (FX_PROVIDER=snapshot uses it only).
"""
import html
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache

import yaml

from app.config import get_settings

_current: ContextVar[str] = ContextVar("currency", default="")


@dataclass
class Rates:
    per_usd: dict[str, float]
    as_of: str
    source: str
    live: bool = False
    notes: list[str] = field(default_factory=list)


@lru_cache
def config() -> dict:
    path = get_settings().rules_dir / "fx.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


CURRENCIES = list(config()["currencies"])


def snapshot() -> Rates:
    s = config()["snapshot"]
    return Rates(per_usd={k: float(v) for k, v in s["per_usd"].items()}, as_of=s["as_of"], source=s["source"])


def parse_boj(page: str) -> Rates | None:
    """Read BOJ counter rates (JMD per unit). Uses the first rate column for each currency on the latest date."""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))
    found, dates = {}, []
    for code, name in config()["boj_names"].items():
        m = re.search(r"(\d{1,2} [A-Z][a-z]{2} \d{4}) " + re.escape(name) + r" ([\d,]+\.\d+)", text)
        if m:
            found[code] = float(m.group(2).replace(",", ""))
            dates.append(datetime.strptime(m.group(1), "%d %b %Y"))
    if "USD" not in found:
        return None
    jmd_per_usd = found["USD"]
    base = snapshot().per_usd
    per_usd = {"USD": 1.0, "JMD": jmd_per_usd}
    for code in CURRENCIES:
        if code in found and code not in per_usd:
            per_usd[code] = jmd_per_usd / found[code]
        per_usd.setdefault(code, base[code])
    return Rates(per_usd=per_usd, as_of=max(dates).strftime("%Y-%m-%d"), source="Bank of Jamaica counter rates", live=True)


_cache: dict = {}


def rates() -> Rates:
    s = get_settings()
    if s.fx_provider != "boj":
        return snapshot()
    hit = _cache.get("r")
    if hit and time.time() - hit[0] < s.fx_cache_hours * 3600:
        return hit[1]
    r = None
    try:
        import httpx
        resp = httpx.get(s.fx_source_url, timeout=4, follow_redirects=True)
        r = parse_boj(resp.text) if resp.status_code == 200 else None
    except Exception:  # network, proxy, layout change: fall back, never break a page
        r = None
    snap = snapshot()
    if r is None or r.as_of < snap.as_of:
        r = snap
        r.notes.append("BOJ rates could not be fetched just now; showing the last saved BOJ rates.")
    _cache["r"] = (time.time(), r)
    return r


# ---------- the person's chosen currency (set per request by app.web.render) ----------
def valid(code: str | None) -> str:
    code = (code or "").upper()
    return code if code in CURRENCIES else config().get("default", "USD")


def use(code: str):
    return _current.set(valid(code))


def current() -> str:
    return _current.get() or config().get("default", "USD")


def symbol(code: str | None = None) -> str:
    return config()["currencies"][code or current()]["symbol"]


def from_jmd(amount_jmd: float, code: str | None = None) -> float:
    r = rates().per_usd
    return amount_jmd / r["JMD"] * r[code or current()]


def to_jmd(amount: float, code: str | None = None) -> float:
    r = rates().per_usd
    return amount / r[code or current()] * r["JMD"]


def parse_to_jmd_cents(value, code: str | None = None) -> int:
    """What the person typed, in their chosen currency, as JMD cents for storage."""
    if value in (None, ""):
        return 0
    cleaned = re.sub(r"[^0-9.]", "", str(value))
    if not cleaned:
        raise ValueError("not a number")
    return int(round(to_jmd(float(cleaned), code) * 100))


def rate_line() -> str:
    r = rates()
    code = current()
    if code == "JMD":
        return f"J${r.per_usd['JMD']:,.2f} = US$1 · {r.source}, {r.as_of}"
    return f"{symbol(code)}1 = J${r.per_usd['JMD'] / r.per_usd[code]:,.2f} · {r.source}, {r.as_of}"

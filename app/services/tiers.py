"""Approval timelines by loan size, from approval_tiers in the country's scoring.yaml."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.rules.engine import RulePack

# Jamaican public holidays to skip when counting business days (extend each year, or load from config).
HOLIDAYS: set[date] = {date(2026, 12, 25), date(2026, 12, 26), date(2027, 1, 1)}


def tiers(rules: RulePack) -> list[dict]:
    return rules.scoring.get("approval_tiers") or [
        {"name": "same_day", "label": "Same day", "max_jmd": None, "business_days": 0, "auto": True}]


def tier_for(amount_jmd: float, rules: RulePack) -> dict:
    for t in tiers(rules):
        if t.get("max_jmd") is None or amount_jmd <= t["max_jmd"]:
            return t
    return tiers(rules)[-1]


def due_by(start: datetime, business_days: int) -> datetime:
    """End of the business day that is `business_days` working days after `start` (Jamaica time)."""
    tz = ZoneInfo(get_settings().timezone)
    d = (start if start.tzinfo else start.replace(tzinfo=timezone.utc)).astimezone(tz).date()
    while d.weekday() >= 5 or d in HOLIDAYS:
        d += timedelta(days=1)
    left = business_days
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5 and d not in HOLIDAYS:
            left -= 1
    return datetime.combine(d, time(17, 0), tzinfo=tz)

"""Step 2 and 4 - Matching and ranking.

Evaluates every programme and incentive in the rule pack against the client profile,
then ranks the ones that fit. Ranking is transparent: each match carries its score
breakdown so the client and officer can see why it is first.
"""
from app.services.money import monthly_payment
from app.rules.engine import RulePack, evaluate

FINANCE_KINDS = ("loan",)
SUPPORT_KINDS = ("grant", "guarantee", "incentive", "support")


def _rank(p: dict, prog: dict, status: str) -> tuple[float, dict]:
    purposes = prog.get("purposes", [])
    wanted = set(p.get("funding_purposes") or [p["funding_purpose"]])
    purpose = 1.0 if wanted & set(purposes) else 0.6 if "any" in purposes else 0.2
    amax, amin, need = prog.get("amount_max"), prog.get("amount_min", 0), p["funding_need"]
    if not amax or need <= 0:
        amount = 0.6
    elif need < amin:
        amount = 0.3
    else:
        amount = min(1.0, amax / need)
    rate = prog.get("rate_pct")
    cost = 1.0 if prog["kind"] != "loan" else (0.5 if rate is None else max(0.0, 1 - (rate - 5) / 20))
    speed = 1.0 if prog.get("same_day_capable") else 0.3
    priority = 1.0 if p["sector"] in prog.get("priority_sectors", []) else 0.5
    certainty = (1.0 if status == "eligible" else 0.6) - (0.1 if prog.get("indicative") else 0)
    parts = {"purpose": 30 * purpose, "amount": 20 * amount, "cost": 15 * cost,
             "speed": 15 * speed, "priority_sector": 10 * priority, "certainty": 10 * certainty}
    return round(sum(parts.values()), 1), {k: round(v, 1) for k, v in parts.items()}


def true_cost(amount: float, prog: dict, months: int | None = None) -> dict | None:
    """Plain-language cost of a loan: monthly payment and total paid back, at the point of decision."""
    if not amount or amount <= 0:
        return None
    months = months or min(prog.get("tenor_max_months") or 60, 60)
    rate = prog.get("rate_pct") or 9.0
    mor = min(prog.get("moratorium_months", 0) or 0, months - 1)
    payment = monthly_payment(amount, rate, months - mor)
    interest_only = amount * rate / 1200 * mor
    total = payment * (months - mor) + interest_only
    return {"months": months, "rate_pct": rate, "moratorium_months": mor, "monthly": round(payment),
            "total": round(total), "interest": round(total - amount)}


def match(p: dict, rules: RulePack) -> list[dict]:
    out = []
    for prog in rules.programmes:
        ev = evaluate(prog.get("conditions", []), p)
        score, parts = _rank(p, prog, ev.status) if ev.status != "not_eligible" else (0.0, {})
        amax = prog.get("amount_max")
        offer = min(p["funding_need"], amax) if (amax and p["funding_need"] > 0) else (amax or 0)
        out.append({
            "id": prog["id"], "name": prog["name"], "agency": prog["agency"], "provider": prog["provider"],
            "kind": prog["kind"], "summary": prog["summary"].strip(),
            "status": ev.status, "met": ev.met, "unmet": ev.unmet, "soft_unmet": ev.soft_unmet,
            "rank_score": score, "rank_parts": parts,
            "amount_max": amax, "amount_min": prog.get("amount_min"), "suggested_amount": offer,
            "rate_pct": prog.get("rate_pct"), "tenor_max_months": prog.get("tenor_max_months"),
            "moratorium_months": prog.get("moratorium_months", 0), "guarantee_pct": prog.get("guarantee_pct", 0),
            "indicative": prog.get("indicative", []), "delivered_by": prog.get("delivered_by", []),
            "same_day_capable": prog.get("same_day_capable", False),
            "documents": prog.get("documents", []), "sources": prog["sources"], "apply_url": prog.get("apply_url") or prog["sources"][0],
            "last_verified": prog["last_verified"],
            "can_apply_here": prog["kind"] == "loan" and prog.get("same_day_capable", False),
            "cost": true_cost(offer, prog) if prog["kind"] == "loan" else None,
        })
    status_order = {"eligible": 0, "likely": 1, "not_eligible": 2}
    out.sort(key=lambda m: (status_order[m["status"]], -m["rank_score"]))
    return out


def split(matches: list[dict]) -> dict:
    fits = [m for m in matches if m["status"] != "not_eligible"]
    return {
        "financing": [m for m in fits if m["kind"] in FINANCE_KINDS],
        "grants": [m for m in fits if m["kind"] == "grant"],
        "incentives": [m for m in fits if m["kind"] == "incentive"],
        "support": [m for m in fits if m["kind"] in SUPPORT_KINDS and m["kind"] not in ("grant", "incentive")],
        "not_eligible": [m for m in matches if m["status"] == "not_eligible"],
    }

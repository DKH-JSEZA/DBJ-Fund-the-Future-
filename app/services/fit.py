"""Step 1 - Fit: classify size, score readiness and explain risk factors.

The score is explainable by design: every factor returns its points, a plain-language
explanation and a tip. Nothing here auto-declines anyone; a low score routes the
application to a facilitation officer and suggests capacity-building support.
"""
from app.models import Business
from app.rules.engine import RulePack
from app.services.money import fmt, from_cents, monthly_payment


def build_profile(b: Business, rules: RulePack) -> dict:
    """Flatten a Business into the field names that rule-pack conditions use (in JMD)."""
    revenue = from_cents(b.annual_revenue_cents)
    need = from_cents(b.funding_need_cents)
    collateral = from_cents(b.collateral_value_cents)
    return {
        "sector": b.sector,
        "parish": b.parish,
        "business_model": b.business_model,
        "registration_type": b.registration_type,
        "registered": b.registration_type != "unregistered",
        "size_class": size_class(b.employees, revenue, rules),
        "annual_revenue": revenue,
        "employees": b.employees,
        "years_operating": b.years_operating,
        "credit_history": b.credit_history,
        "tax_compliant": b.tax_compliant,
        "jamaican_owned_pct": b.jamaican_owned_pct,
        "women_owned": b.women_owned,
        "youth_owned": b.youth_owned,
        "exporter": b.exporter or b.business_model == "export",
        "export_interest": b.exporter or b.business_model in ("export", "b2b", "mixed"),
        "digital_payments": b.digital_payments,
        "hurricane_affected": b.hurricane_affected,
        "damage_estimate": from_cents(b.damage_estimate_cents),
        "funding_need": need,
        "funding_purpose": b.funding_purpose,
        "funding_purposes": list(b.funding_purposes or [b.funding_purpose]),
        "has_existing_debt": b.existing_debt_monthly_cents > 0,
        "has_collateral_gap": collateral < need,
        "monthly_inflow": from_cents(b.monthly_inflow_cents),
        "monthly_outflow": from_cents(b.monthly_outflow_cents),
        "existing_debt_monthly": from_cents(b.existing_debt_monthly_cents),
        "collateral_value": collateral,
    }


def size_class(employees: int, revenue: float, rules: RulePack) -> str:
    classes = rules.scoring["size_classes"]
    order = [c["name"] for c in classes]
    by_emp = next(c["name"] for c in classes if employees <= c["max_employees"])
    by_rev = next(c["name"] for c in classes if revenue <= c["max_revenue"])
    return max(by_emp, by_rev, key=order.index)


def debt_service_cover(p: dict, amount: float, rate_pct: float, months: int) -> tuple[float, float]:
    """Returns (DSCR, new monthly payment). DSCR = free monthly cash / new payment."""
    free_cash = p["monthly_inflow"] - p["monthly_outflow"] - p["existing_debt_monthly"]
    payment = monthly_payment(amount, rate_pct, months) if amount > 0 else 0.0
    if payment <= 0:
        return (99.0 if free_cash > 0 else 0.0), 0.0
    return free_cash / payment, payment


def _f(key, label, score, explanation, tip=None):
    return {"key": key, "label": label, "score": round(max(0.0, min(1.0, score)), 3),
            "explanation": explanation, "tip": tip}


def assess(p: dict, rules: RulePack) -> dict:
    sc = rules.scoring
    w = sc["weights"]
    factors = []

    # Cash flow
    dscr, payment = debt_service_cover(p, p["funding_need"], sc["assumed_rate_pct"], sc["assumed_tenor_months"])
    if dscr >= 2:
        s = 1.0
    elif dscr >= 1.25:
        s = 0.7 + 0.3 * (dscr - 1.25) / 0.75
    elif dscr >= 1:
        s = 0.5 + 0.2 * (dscr - 1) / 0.25
    else:
        s = max(0.0, 0.5 * dscr)
    factors.append(_f("cash_flow", "Cash flow can cover repayments", s,
                      f"Your free monthly cash covers an estimated repayment of {fmt(int(payment * 100))} about {min(dscr, 9.9):.1f} times."
                      if payment else "You did not request a loan amount, so we looked at your monthly surplus only.",
                      None if s >= 0.7 else "Lenders look for at least 1.25 times cover. A smaller amount or longer term helps."))

    # Credit history
    ch = {"good": 1.0, "limited": 0.6, "none": 0.45, "adverse": 0.1}[p["credit_history"]]
    factors.append(_f("credit_history", "Credit history", ch,
                      {"good": "You have repaid credit on time.",
                       "limited": "You have a short borrowing history.",
                       "none": "You have no formal borrowing history yet. That is common and not a barrier on its own.",
                       "adverse": "Missed payments in the past will need a conversation with the lender."}[p["credit_history"]],
                      None if ch >= 0.6 else "Regular sales through a bank account or digital payments build a track record."))

    # Track record
    y = p["years_operating"]
    tr = 1.0 if y >= 3 else 0.8 if y >= 2 else 0.6 if y >= 1 else 0.3
    factors.append(_f("track_record", "Time in business", tr, f"Operating for {y:g} year(s).",
                      None if y >= 2 else "Some programmes (like the CEF general track) need 24 months; start-up tracks exist."))

    # Formality
    fm = (0.5 if p["registered"] else 0.0) + (0.5 if p["tax_compliant"] else 0.0)
    tip = []
    if not p["registered"]:
        tip.append("Register your business name with the Companies Office of Jamaica.")
    if not p["tax_compliant"]:
        tip.append("Request a Tax Compliance Letter from TAJ.")
    factors.append(_f("formality", "Registration and tax compliance", fm,
                      "Registered and tax compliant." if fm == 1 else "Some formal requirements are outstanding.",
                      " ".join(tip) or None))

    # Collateral (after a DBJ guarantee, which covers 80-90% of eligible loans)
    need = p["funding_need"]
    cef_ok = p["annual_revenue"] <= 425_000_000 and p["credit_history"] != "adverse" and y >= 1
    if need <= 0:
        co = 1.0
        expl = "No loan amount requested yet."
    else:
        cover = p["collateral_value"] / need
        if cef_ok:
            cover += 0.8
        co = min(1.0, cover)
        expl = (f"Your collateral covers {p['collateral_value'] / need:.0%} of the amount"
                + (", and a DBJ guarantee can cover most of the rest." if cef_ok else "."))
    factors.append(_f("collateral", "Collateral, after a DBJ guarantee", co, expl,
                      None if co >= 0.8 else "Ask about the Credit Enhancement Facility, or borrow a smaller amount."))

    # Sector resilience (includes climate exposure)
    risk = sc["sector_risk"].get(p["sector"], 0.5)
    sr = 1 - risk
    if p["hurricane_affected"]:
        sr = max(0.0, sr - 0.1)
    factors.append(_f("sector_resilience", "Sector and climate resilience", sr,
                      "Your sector has higher exposure to weather and market shocks." if risk >= 0.55
                      else "Your sector has moderate exposure to shocks.",
                      "Insurance and a simple continuity plan improve resilience." if sr < 0.5 else None))

    for f in factors:
        f["weight"] = w[f["key"]]
        f["points"] = round(f["score"] * w[f["key"]], 1)
    score = int(round(sum(f["points"] for f in factors)))
    grade = next(g["grade"] for g in sc["grades"] if score >= g["min_score"])
    return {"size_class": p["size_class"], "readiness_score": score, "risk_grade": grade,
            "factors": factors, "dscr": round(dscr, 2), "estimated_payment": round(payment, 2)}


def readiness_checklist(p: dict, b: Business) -> list[dict]:
    """A short, plain-language list of what makes an application strong, ticked from the profile."""
    nids = b.nids_status == "verified"
    free = p["monthly_inflow"] - p["monthly_outflow"] - p["existing_debt_monthly"]
    return [
        {"ok": nids, "label": "National ID (NIDS) added",
         "help": "Add your NIDS number or a photo of the card on the Fit form. Then you won't need any other documents."},
        {"ok": nids or bool(b.trn_encrypted), "label": "TRN on file",
         "help": "Lenders use it for the identity and credit check. NIDS fills it in for you."},
        {"ok": p["registered"], "label": "Business registered",
         "help": "Registering with the Companies Office of Jamaica (COJ) opens more programmes. JBDC can help for free."},
        {"ok": p["tax_compliant"], "label": "Taxes up to date",
         "help": "A Tax Compliance Letter from TAJ speeds up approval."},
        {"ok": free > 0, "label": "More money coming in than going out",
         "help": "Lenders check you can afford the repayment from what is left each month."},
        {"ok": p["digital_payments"], "label": "Sales paid by card, bank or mobile money",
         "help": "Digital payments build a record lenders can see, even if you mostly use cash today."},
    ]

"""Money helpers. Amounts are integer cents everywhere in the database."""


def to_cents(jmd: float | int | str | None) -> int:
    if jmd in (None, ""):
        return 0
    cleaned = str(jmd).replace(",", "").replace("$", "").replace("J", "").strip()
    return int(round(float(cleaned) * 100))


def from_cents(cents: int | None) -> float:
    return (cents or 0) / 100


def fmt(cents: int | None, short: bool = False) -> str:
    v = from_cents(cents)
    if short:
        for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
            if abs(v) >= div:
                n = v / div
                return f"J${n:,.1f}{suf}".replace(".0" + suf, suf)
    return f"J${v:,.0f}"


def monthly_payment(principal: float, annual_rate_pct: float, months: int) -> float:
    """Standard amortising (annuity) payment."""
    if months <= 0:
        return principal
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return principal / months
    return principal * r / (1 - (1 + r) ** -months)


def repayment_schedule(principal: float, annual_rate_pct: float, months: int, moratorium: int = 0) -> list[dict]:
    """Interest-only during moratorium, then amortising. Returns monthly rows."""
    rows, balance, r = [], principal, annual_rate_pct / 100 / 12
    for m in range(1, moratorium + 1):
        interest = balance * r
        rows.append({"month": m, "payment": interest, "interest": interest, "principal": 0.0, "balance": balance})
    remaining = max(months - moratorium, 1)
    pay = monthly_payment(balance, annual_rate_pct, remaining)
    for m in range(moratorium + 1, moratorium + remaining + 1):
        interest = balance * r
        princ = min(pay - interest, balance)
        balance = max(balance - princ, 0.0)
        rows.append({"month": m, "payment": interest + princ, "interest": interest, "principal": princ, "balance": balance})
    return rows

"""Money helpers. Amounts are integer cents everywhere in the database."""


def to_cents(jmd: float | int | str | None) -> int:
    if jmd in (None, ""):
        return 0
    cleaned = str(jmd).replace(",", "").replace("$", "").replace("J", "").strip()
    return int(round(float(cleaned) * 100))


def from_cents(cents: int | None) -> float:
    return (cents or 0) / 100


def fmt(cents: int | None, short: bool = False, currency: str | None = None) -> str:
    """Formats JMD cents in the person's chosen currency (see app/services/fx.py)."""
    from app.services import fx
    code = currency or fx.current()
    v = fx.from_jmd(from_cents(cents), code)
    sym = fx.symbol(code)
    sign = "-" if v < 0 else ""
    v = abs(v)
    if short:
        for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
            if v >= div:
                n = v / div
                return f"{sign}{sym}{n:,.1f}{suf}".replace(".0" + suf, suf)
    return f"{sign}{sym}{v:,.0f}"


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

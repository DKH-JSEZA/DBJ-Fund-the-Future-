"""Digital wallet. Balance is always derived from the append-only ledger."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations import registry
from app.models import User, Wallet, WalletEntry


def get_or_create_wallet(db: Session, user: User) -> Wallet:
    w = db.scalar(select(Wallet).where(Wallet.user_id == user.id))
    if not w:
        w = Wallet(user_id=user.id)
        db.add(w)
        db.flush()
    return w


def balance_cents(db: Session, wallet: Wallet) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(WalletEntry.amount_cents), 0))
                         .where(WalletEntry.wallet_id == wallet.id, WalletEntry.status == "completed")))


def credit(db: Session, wallet: Wallet, amount_cents: int, kind: str, description: str,
           external_ref: str | None = None, application_id: str | None = None, counterparty: str | None = None) -> WalletEntry:
    e = WalletEntry(wallet_id=wallet.id, kind=kind, amount_cents=abs(amount_cents), description=description,
                    external_ref=external_ref, application_id=application_id, counterparty=counterparty)
    db.add(e)
    return e


class InsufficientFunds(Exception):
    pass


class PaymentFailed(Exception):
    pass


def send_out(db: Session, wallet: Wallet, amount_cents: int, kind: str, bank: str, account: str,
             payee: str, memo: str) -> WalletEntry:
    if amount_cents <= 0:
        raise PaymentFailed("Enter an amount above zero.")
    # Lock-free check is fine for the prototype; production should use SELECT ... FOR UPDATE
    # on the wallet row (PostgreSQL) to serialise concurrent payouts.
    if balance_cents(db, wallet) < amount_cents:
        raise InsufficientFunds("That is more than your available balance.")
    rail = registry.payments()
    if kind == "prepaid_card":
        result = rail.load_prepaid_card(bank, account, payee, amount_cents)
        desc, party = memo or "Prepaid card to pick up", f"{payee} · {bank}, {account}"
    elif kind == "jamdex":
        result = rail.jamdex_transfer(account, bank, amount_cents, memo)
        desc, party = memo or "JAM-DEX digital wallet", f"{payee} · {bank} ••••{account[-4:]}"
    else:
        result = rail.transfer_out(account, bank, amount_cents, memo)
        desc = memo or ("Supplier payment" if kind == "supplier_payment" else "Transfer to bank")
        party = f"{payee} · {bank} ••••{account[-4:]}"
    if not result.success:
        raise PaymentFailed(result.message)
    e = WalletEntry(wallet_id=wallet.id, kind=kind, amount_cents=-amount_cents,
                    description=desc[:255], counterparty=party[:200], external_ref=result.reference)
    db.add(e)
    return e


def loan_tracker(db: Session, wallet: Wallet, app) -> dict:
    """Where a disbursed loan stands: schedule, what has been repaid from the wallet, what is next."""
    from datetime import datetime, timezone
    from app.services.money import from_cents, repayment_schedule
    sched = repayment_schedule(from_cents(app.amount_cents), app.rate_pct or 0, app.tenor_months or 12, app.moratorium_months or 0)
    tag = f"Loan repayment {app.reference}"
    paid_cents = -(db.scalar(select(func.coalesce(func.sum(WalletEntry.amount_cents), 0)).where(
        WalletEntry.wallet_id == wallet.id, WalletEntry.kind == "repayment", WalletEntry.description == tag)) or 0)
    total = sum(r["payment"] for r in sched)
    paid = paid_cents / 100
    start = app.disbursed_at or datetime.now(timezone.utc)
    rows, cum, nxt = [], 0.0, None
    for r in sched:
        cum += r["payment"]
        due = add_months(start, r["month"])
        status = "paid" if paid + 0.5 >= cum else ("part" if paid > cum - r["payment"] else "due")
        rows.append({**r, "due": due, "status": status})
        if nxt is None and status != "paid":
            nxt = {**r, "due": due, "still": cum - paid}
    return {"schedule": rows, "total": total, "paid": paid, "remaining": max(total - paid, 0.0),
            "pct": min(100, round(paid / total * 100)) if total else 100, "next": nxt, "tag": tag,
            "months_paid": sum(1 for r in rows if r["status"] == "paid")}


def add_months(d, n: int):
    import calendar
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def repay(db: Session, wallet: Wallet, app, amount_cents: int) -> WalletEntry:
    import secrets
    if amount_cents <= 0:
        raise PaymentFailed("Enter an amount above zero.")
    if balance_cents(db, wallet) < amount_cents:
        raise InsufficientFunds("That is more than your available balance.")
    left = loan_tracker(db, wallet, app)["remaining"]
    if amount_cents > round(left * 100) + 100:
        raise PaymentFailed("That is more than you still owe on this loan.")
    e = WalletEntry(wallet_id=wallet.id, kind="repayment", amount_cents=-amount_cents,
                    description=f"Loan repayment {app.reference}", counterparty=app.lender,
                    external_ref=f"RPY-{secrets.token_hex(4).upper()}")
    db.add(e)
    return e

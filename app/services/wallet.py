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
    result = registry.payments().transfer_out(account, bank, amount_cents, memo)
    if not result.success:
        raise PaymentFailed(result.message)
    e = WalletEntry(wallet_id=wallet.id, kind=kind, amount_cents=-amount_cents,
                    description=memo or ("Supplier payment" if kind == "supplier_payment" else "Transfer to bank"),
                    counterparty=f"{payee} · {bank} ••••{account[-4:]}", external_ref=result.reference)
    db.add(e)
    return e

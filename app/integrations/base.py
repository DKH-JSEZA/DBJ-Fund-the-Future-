"""Integration contracts. Every external system the platform needs is behind one of these
interfaces. The prototype ships mock adapters; DBJ swaps in real adapters by implementing the
same interface and setting the provider name in the environment (see registry.py).
"""
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class KycResult:
    passed: bool
    reference: str
    notes: list[str] = field(default_factory=list)


@dataclass
class BureauReport:
    score: int            # 300..850 style score
    open_accounts: int
    delinquencies: int
    reference: str


@dataclass
class LoanAccount:
    account_ref: str
    lender: str


@dataclass
class PaymentResult:
    success: bool
    reference: str
    message: str = ""


class KycProvider(Protocol):
    def verify(self, full_name: str, trn: str | None, email: str) -> KycResult: ...


class CreditBureau(Protocol):
    def report(self, trn: str | None, declared_history: str) -> BureauReport: ...


class CoreBanking(Protocol):
    """Lender / DBJ loan system: books the loan account once approved."""
    def open_loan(self, lender: str, application_ref: str, amount_cents: int, rate_pct: float,
                  tenor_months: int) -> LoanAccount: ...


class PaymentRail(Protocol):
    """Moves money: disbursement into the wallet and transfers out (e.g. JamClear RTGS / ACH)."""
    def disburse(self, loan_account_ref: str, amount_cents: int) -> PaymentResult: ...
    def transfer_out(self, destination_account: str, bank: str, amount_cents: int, memo: str) -> PaymentResult: ...

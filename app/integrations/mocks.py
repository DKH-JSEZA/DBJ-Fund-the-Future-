"""Mock adapters. Deterministic, so demos and tests are repeatable. Clearly labelled MOCK in
every reference they return so mock data can never be mistaken for a real transaction."""
import hashlib
import re
import secrets

from app.integrations.base import BureauReport, KycResult, LoanAccount, PaymentResult


def _ref(prefix: str) -> str:
    return f"MOCK-{prefix}-{secrets.token_hex(4).upper()}"


class MockKyc:
    def verify(self, full_name, trn, email):
        notes = []
        ok = bool(full_name and len(full_name.split()) >= 2)
        if not ok:
            notes.append("Full legal name needed (first and last name).")
        if not trn or not re.fullmatch(r"\d{9}", trn):
            ok = False
            notes.append("TRN must be 9 digits.")
        return KycResult(passed=ok, reference=_ref("KYC"), notes=notes)


class MockCreditBureau:
    BASE = {"good": 720, "limited": 640, "none": 600, "adverse": 480}

    def report(self, trn, declared_history):
        jitter = int(hashlib.sha256((trn or "x").encode()).hexdigest(), 16) % 40 - 20
        score = self.BASE.get(declared_history, 600) + jitter
        return BureauReport(score=score,
                            open_accounts=0 if declared_history in ("none",) else 2,
                            delinquencies=2 if declared_history == "adverse" else 0,
                            reference=_ref("CB"))


class MockCoreBanking:
    def open_loan(self, lender, application_ref, amount_cents, rate_pct, tenor_months):
        return LoanAccount(account_ref=_ref("LN"), lender=lender)


class MockPaymentRail:
    def disburse(self, loan_account_ref, amount_cents):
        return PaymentResult(success=True, reference=_ref("DSB"), message="Disbursed to wallet (mock)")

    def transfer_out(self, destination_account, bank, amount_cents, memo):
        if not re.fullmatch(r"\d{6,20}", destination_account or ""):
            return PaymentResult(success=False, reference="", message="Account number must be 6 to 20 digits.")
        return PaymentResult(success=True, reference=_ref("TRF"), message=f"Sent to {bank} (mock)")

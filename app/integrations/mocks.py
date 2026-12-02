"""Mock adapters. Deterministic, so demos and tests are repeatable. Clearly labelled MOCK in
every reference they return so mock data can never be mistaken for a real transaction."""
import hashlib
import re
import secrets

from app.integrations.base import BureauReport, KycResult, LoanAccount, NidsResult, PaymentResult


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


class MockNids:
    """Deterministic NIDS stand-in. A number ending in 000 fails, so demos can show the fallback."""
    def _trn(self, seed: str) -> str:
        return str(100_000_000 + int(hashlib.sha256(seed.encode()).hexdigest(), 16) % 899_999_999)

    def verify_number(self, nin, full_name):
        if nin.endswith("000"):
            return NidsResult(False, _ref("NIDS"), notes=["NIDS could not confirm that number. Check it, or upload a photo of the card."])
        return NidsResult(True, _ref("NIDS"), linked_trn=self._trn(nin))

    def verify_card(self, image, content_type, full_name):
        if len(image) < 2_000:
            return NidsResult(False, _ref("NIDS"), notes=["The photo was too small to read. Try again in good light."])
        return NidsResult(True, _ref("NIDS"), linked_trn=self._trn(hashlib.sha256(image).hexdigest()))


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

    def load_prepaid_card(self, bank, pickup, holder, amount_cents):
        """A prepaid debit card in the holder's name, ready next business day at the chosen branch."""
        if len((pickup or "").strip()) < 3:
            return PaymentResult(success=False, reference="", message="Choose the branch or town where you will pick up the card.")
        return PaymentResult(success=True, reference=_ref("PPC"), message=f"Prepaid card at {bank}, {pickup} (mock)")

    def jamdex_transfer(self, phone, provider, amount_cents, memo):
        """JAM-DEX (Bank of Jamaica digital currency) to a wallet linked to a Jamaican mobile number."""
        digits = re.sub(r"\D", "", phone or "")
        if len(digits) == 7:
            digits = "876" + digits
        if not re.fullmatch(r"1?(876|658)\d{7}", digits):
            return PaymentResult(success=False, reference="", message="Enter the Jamaican mobile number linked to the JAM-DEX wallet.")
        return PaymentResult(success=True, reference=_ref("JMD"), message=f"JAM-DEX sent via {provider} (mock)")

import re

from tests.conftest import BAKER, PW, csrf, register


def test_home_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/healthz").json()["status"] == "ok"


def test_pages_require_login(client):
    r = client.get("/wallet", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_weak_password_rejected(client):
    r = client.post("/register", data={"full_name": "A B", "email": "weak@test.jm", "password": "short",
                                       "consent_account": "true"})
    assert r.status_code == 400 and "10 characters" in r.text


def test_full_same_day_journey(client):
    r = register(client, "baker@test.jm")
    # Step 2: matches include real recovery and growth programmes, ranked, with their decision time
    assert "M5 Business Recovery: R3 Rebuild" in r.text
    assert "Fasst Biz Grant" in r.text
    assert "Credit Enhancement Facility" in r.text
    assert "Within 10 business days" in r.text
    token = csrf(r.text)
    # Step 4: a loan in the same-day tier (up to J$2.5M) -> approved and paid today
    r = client.post("/apply/dbj-microfinance", data={"amount": "50000", "tenor_months": "12",
                                                     "lender": "Dolla Financial",
                                                     "consent_share": "true", "consent_bureau": "true",
                                                     "declaration": "true", "csrf_token": token})
    assert r.status_code == 200
    assert "Approved and paid" in r.text, r.text[:2000]
    w = client.get("/api/v1/me/wallet").json()
    assert w["balance_cents"] == 50_000_00
    # Wallet: send part of it to a supplier
    page = client.get("/wallet")
    r = client.post("/wallet/send", data={"kind": "supplier_payment", "amount": "40000", "bank": "NCB",
                                          "account": "0012345678", "payee": "Oven Supplies Ltd", "memo": "Deck oven deposit",
                                          "csrf_token": csrf(page.text)})
    assert "Sent. Reference MOCK-TRF" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 10_000_00
    # Prepaid card for pick-up at a branch, and JAM-DEX to a phone wallet
    page = client.get("/wallet")
    assert "Find a bank near me" in page.text and "JAM-DEX" in page.text
    r = client.post("/wallet/send", data={"kind": "prepaid_card", "amount": "4000", "pickup_bank": "JN Bank",
                                          "pickup": "Santa Cruz", "payee": "Marcia Thompson", "csrf_token": csrf(page.text)})
    assert "Pick it up at JN Bank, Santa Cruz" in r.text
    r = client.post("/wallet/send", data={"kind": "jamdex", "amount": "3000", "phone": "876 555 0123",
                                          "wallet_provider": "Lynk", "csrf_token": csrf(r.text)})
    assert "Sent to the JAM-DEX wallet" in r.text
    r = client.post("/wallet/send", data={"kind": "jamdex", "amount": "1", "phone": "12",
                                          "csrf_token": csrf(r.text)})
    assert "mobile number linked" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 3_000_00
    # Split: J$1,000 to a supplier, J$500 on a prepaid card, the rest to my bank, all at once
    page = client.get("/wallet")
    assert "Share your money across different ways" in page.text
    r = client.post("/wallet/split", data={"sup_amount": "5000", "sup_payee": "Flour Co", "sup_bank": "NCB",
                                           "sup_account": "0012345678", "card_amount": "500", "card_bank": "JN Bank",
                                           "card_pickup": "Santa Cruz", "bank_rest": "1", "bank_bank": "NCB",
                                           "bank_account": "0099887766", "csrf_token": csrf(page.text)})
    assert "adds up to more than your balance" in r.text
    r = client.post("/wallet/split", data={"sup_amount": "1000", "sup_payee": "Flour Co", "sup_bank": "NCB",
                                           "sup_account": "12", "card_amount": "500", "card_pickup": "Santa Cruz",
                                           "bank_rest": "1", "bank_bank": "NCB", "bank_account": "0099887766",
                                           "csrf_token": csrf(r.text)})
    assert "Nothing was sent" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 3_000_00
    r = client.post("/wallet/split", data={"sup_amount": "1000", "sup_payee": "Flour Co", "sup_bank": "NCB",
                                           "sup_account": "0012345678", "card_amount": "500", "card_bank": "JN Bank",
                                           "card_pickup": "Santa Cruz", "bank_rest": "1", "bank_bank": "NCB",
                                           "bank_account": "0099887766", "csrf_token": csrf(r.text)})
    assert "Sent in 3 parts" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 0
    # Overdraw is refused
    r = client.post("/wallet/send", data={"amount": "99999999", "bank": "NCB", "account": "0012345678",
                                          "csrf_token": csrf(r.text)})
    assert "more than your available balance" in r.text


def test_approval_tiers_by_amount(client):
    from datetime import datetime
    from app.rules.engine import get_rules
    from app.services import tiers
    rules = get_rules()
    assert [tiers.tier_for(a, rules)["name"] for a in (50_000, 2_500_000, 2_500_001, 10_000_000, 25_000_000, 25_000_001)] == \
        ["same_day", "same_day", "two_days", "two_days", "five_days", "ten_days"]
    friday = datetime(2026, 12, 4, 15, 0)
    assert tiers.due_by(friday, 2).date().isoformat() == "2026-12-08"  # skips the weekend
    assert tiers.due_by(friday, 0).date().isoformat() == "2026-12-04"
    # A J$2.5M loan is in the automatic same-day tier
    r = register(client, "tier@test.jm")
    r = client.post("/apply/dbj-m5-rebuild", data={"amount": "2500000", "tenor_months": "60", "lender": "JN Bank",
                                                   "consent_share": "true", "consent_bureau": "true",
                                                   "declaration": "true", "csrf_token": csrf(r.text)})
    assert "Approved and paid" in r.text, r.text[:1500]
    # Loan tracker on the wallet: pay J$100,000 back, then download the schedule
    page = client.get("/wallet")
    assert "Loan tracker" in page.text and "Repayment calculator" in page.text
    import re as _re
    app_id = _re.search(r'name="app_id" value="([^"]+)"', page.text).group(1)
    r = client.post("/wallet/repay", data={"app_id": app_id, "amount": "100000", "csrf_token": csrf(page.text)})
    assert "Payment received by JN Bank" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 2_400_000_00
    csv_text = client.get(f"/applications/{app_id}/schedule.csv").text
    assert csv_text.startswith("Repayment schedule") and "Due date" in csv_text and "Paid so far J$100,000.00" in csv_text
    r = client.post("/wallet/repay", data={"app_id": app_id, "amount": "99999999", "csrf_token": csrf(r.text)})
    assert "more than" in r.text
    # J$3M goes to the officer queue with a 2-business-day due date
    page = client.get("/apply/dbj-m5-rebuild")
    r = client.post("/apply/dbj-m5-rebuild", data={"amount": "3000000", "tenor_months": "60", "lender": "JN Bank",
                                                   "consent_share": "true", "consent_bureau": "true",
                                                   "declaration": "true", "csrf_token": csrf(page.text)})
    assert "Decision expected by" in r.text and "within 2 business days" in r.text.lower()


def test_csrf_required(client):
    register(client, "csrf@test.jm")
    r = client.post("/wallet/send", data={"amount": "1", "bank": "NCB", "account": "0012345678"})
    assert r.status_code == 403


def test_large_loan_referred_then_officer_approves(client, officer_client):
    big = {**BAKER, "funding_need": "20000000"}
    r = register(client, "big@test.jm", big)
    r = client.post("/apply/dbj-m5-rebuild", data={"amount": "20000000", "tenor_months": "120", "lender": "JN Bank",
                                                   "consent_share": "true", "consent_bureau": "true",
                                                   "declaration": "true", "csrf_token": csrf(r.text)})
    assert "With a facilitation officer" in r.text
    app_id = str(r.url).rsplit("/", 1)[-1]
    desk = officer_client.get("/officer")
    assert "Applications waiting for you" in desk.text and app_id in desk.text
    page = officer_client.get(f"/officer/applications/{app_id}")
    r = officer_client.post(f"/officer/applications/{app_id}/decision",
                            data={"decision": "approve", "reason": "Strong recovery plan.", "csrf_token": csrf(page.text)})
    assert r.status_code == 200
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 20_000_000_00
    apps = client.get("/api/v1/me/applications").json()
    assert apps[0]["status"] == "disbursed"


def test_clients_cannot_open_officer_desk(client):
    register(client, "nosy@test.jm")
    assert client.get("/officer").status_code == 403


def test_assistant_faq_and_escalation(client, officer_client):
    r = register(client, "chat@test.jm")
    page = client.get("/assistant")
    r = client.post("/assistant/ask", data={"question": "I don't have collateral, can DBJ help?", "csrf_token": csrf(page.text)})
    assert "Credit Enhancement Facility" in r.text
    r = client.post("/assistant/ask", data={"question": "Can I speak to a person please?", "csrf_token": csrf(r.text)})
    assert "facilitation officer has been asked" in r.text
    desk = officer_client.get("/officer")
    esc_id = re.search(r"/officer/escalations/([0-9a-f-]{36})", desk.text).group(1)
    page = officer_client.get(f"/officer/escalations/{esc_id}")
    officer_client.post(f"/officer/escalations/{esc_id}", data={"action": "reply", "message": "Hi Marcia, Simone here.",
                                                                "csrf_token": csrf(page.text)})
    assert "Hi Marcia, Simone here." in client.get("/assistant").text


def test_privacy_export_and_delete(client):
    register(client, "gone@test.jm")
    data = client.get("/privacy/export").json()
    assert data["business"]["trn"] == "123456789"
    assert "password_hash" not in data["user"]
    page = client.get("/privacy")
    r = client.post("/privacy/delete", data={"confirm": "DELETE", "csrf_token": csrf(page.text)})
    assert "deleted" in str(r.url)
    r = client.post("/login", data={"email": "gone@test.jm", "password": PW})
    assert r.status_code == 401


def test_login_lockout(client):
    register(client, "lock@test.jm")
    client.cookies.clear()
    for _ in range(5):
        client.post("/login", data={"email": "lock@test.jm", "password": "wrong-password-1A"})
    r = client.post("/login", data={"email": "lock@test.jm", "password": PW})
    assert r.status_code == 429


def test_open_api(client):
    progs = client.get("/api/v1/programmes").json()["programmes"]
    assert len(progs) >= 20 and all(p["sources"] for p in progs)
    r = client.post("/api/v1/fit/check", json={"sector": "manufacturing", "hurricane_affected": False,
                                               "funding_purpose": "equipment", "funding_need_jmd": 8000000})
    body = r.json()
    assert body["matches"]["financing"][0]["id"] == "dbj-orbit"

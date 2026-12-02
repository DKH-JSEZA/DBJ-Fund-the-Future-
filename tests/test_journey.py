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
    # Step 2: matches include real recovery and growth programmes, ranked
    assert "M5 Business Recovery: R3 Rebuild" in r.text
    assert "Fasst Biz Grant" in r.text
    assert "Credit Enhancement Facility" in r.text
    token = csrf(r.text)
    # Step 4: apply for an amount under the auto-approve limit -> approved and paid today
    r = client.post("/apply/dbj-m5-rebuild", data={"amount": "2500000", "tenor_months": "60", "lender": "JN Bank",
                                                   "consent_share": "true", "consent_bureau": "true",
                                                   "declaration": "true", "csrf_token": token})
    assert r.status_code == 200
    assert "Approved and paid" in r.text, r.text[:2000]
    w = client.get("/api/v1/me/wallet").json()
    assert w["balance_cents"] == 2_500_000_00
    # Wallet: send part of it to a supplier
    page = client.get("/wallet")
    r = client.post("/wallet/send", data={"kind": "supplier_payment", "amount": "400000", "bank": "NCB",
                                          "account": "0012345678", "payee": "Oven Supplies Ltd", "memo": "Deck oven deposit",
                                          "csrf_token": csrf(page.text)})
    assert "Sent. Reference MOCK-TRF" in r.text
    assert client.get("/api/v1/me/wallet").json()["balance_cents"] == 2_100_000_00
    # Overdraw is refused
    r = client.post("/wallet/send", data={"amount": "99999999", "bank": "NCB", "account": "0012345678",
                                          "csrf_token": csrf(r.text)})
    assert "more than your available balance" in r.text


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

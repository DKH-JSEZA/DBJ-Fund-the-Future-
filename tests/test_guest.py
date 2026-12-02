"""Guests can check their fit without an account; signing up to apply carries the answers over."""
from tests.conftest import BAKER


def test_guest_fit_then_signup_carries_answers(client):
    page = client.get("/business")
    assert page.status_code == 200 and "No account needed" in page.text and 'name="nin"' not in page.text
    r = client.post("/business", data={**BAKER, "trn": "123456789"})
    assert r.url.path == "/matches" and "checking as a guest" in r.text
    assert "/register?next=/apply/" in r.text
    cookie = client.cookies.get("dbj_guest_fit")
    assert cookie and "123456789" not in cookie  # TRN never rides in the guest cookie
    nxt = r.text.split("/register?next=")[1].split('"')[0]
    reg = client.get(f"/register?next={nxt}")
    assert "will be saved to your new account" in reg.text and f'name="next" value="{nxt}"' in reg.text
    done = client.post("/register", data={"full_name": "Guest Baker", "email": "guest@bakery.jm", "password": "Guest-Pass-2026",
                                          "consent_account": "true", "next": nxt})
    assert done.url.path == nxt and done.status_code == 200
    assert not client.cookies.get("dbj_guest_fit")
    biz = client.get("/business")
    assert f'value="{BAKER["name"]}"' in biz.text


def test_tampered_guest_cookie_is_ignored(client):
    client.cookies.set("dbj_guest_fit", "e30.deadbeef")
    assert client.get("/matches").url.path == "/business"

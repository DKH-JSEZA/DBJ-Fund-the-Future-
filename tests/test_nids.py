"""NIDS on the Fit form: a typed number or a card photo waives every other document."""
from pathlib import Path

from tests.conftest import BAKER, PW, csrf

NO_TRN = {k: v for k, v in BAKER.items() if k not in ("trn", "annual_revenue")}


def _start(c, email):
    r = c.post("/register", data={"full_name": "Marcia Thompson", "email": email, "password": PW,
                                  "consent_account": "true", "consent_share": "true"})
    assert "/business" in str(r.url)
    return r


def test_fit_form_is_a_short_wizard(client):
    r = _start(client, "wiz@test.jm")
    assert "data-wizard" in r.text and "1. Your business" in r.text and "3. What you need" in r.text
    assert 'name="nin"' in r.text and 'name="nids_card"' in r.text


def test_nids_number_waives_documents_and_fills_trn(client):
    r = _start(client, "nids@test.jm")
    r = client.post("/business", data={**NO_TRN, "nin": "123 456 789", "csrf_token": csrf(r.text)})
    assert "/matches" in str(r.url), r.text[:800]
    assert "none needed. Your National ID (NIDS) covers it" in r.text
    assert "You pay back" in r.text and "Ready to apply?" in r.text
    page = client.get("/apply/dbj-m5-rebuild")
    assert "None needed." in page.text and "Add your TRN" not in page.text
    r = client.post("/apply/dbj-m5-rebuild", data={"amount": "2500000", "tenor_months": "60", "lender": "JN Bank",
                                                   "consent_share": "true", "consent_bureau": "true",
                                                   "declaration": "true", "csrf_token": csrf(page.text)})
    assert "Approved and paid" in r.text and "Identity check needs review" not in r.text, r.text[:1500]
    exported = client.get("/privacy/export").json()
    assert exported["business"]["nin"] == "123456789" and exported["business"]["nids_status"] == "verified"
    # yearly sales were left blank, so they come from money in x 12
    assert exported["business"]["annual_revenue_cents"] == 850_000_00 * 12


def test_nids_card_photo_is_stored_encrypted(client):
    r = _start(client, "card@test.jm")
    photo = b"\xff\xd8\xff" + b"x" * 5000
    r = client.post("/business", data={**NO_TRN, "csrf_token": csrf(r.text)},
                    files={"nids_card": ("card.jpg", photo, "image/jpeg")})
    assert "/matches" in str(r.url), r.text[:800]
    assert "covers it" in r.text
    stored = list(Path(__import__("os").environ["UPLOAD_DIR"]).glob("*-nids.bin"))
    assert stored and all(photo not in p.read_bytes() for p in stored)


def test_unconfirmed_nids_keeps_documents(client):
    r = _start(client, "nidsfail@test.jm")
    r = client.post("/business", data={**BAKER, "nin": "123456000", "csrf_token": csrf(r.text)})
    assert "NIDS could not confirm" in r.text
    m = client.get("/matches")
    assert "Add your NIDS ID</a> to skip these" in m.text


def test_bad_upload_type_rejected(client):
    r = _start(client, "badfile@test.jm")
    r = client.post("/business", data={**BAKER, "csrf_token": csrf(r.text)},
                    files={"nids_card": ("x.exe", b"MZ" * 2000, "application/octet-stream")})
    assert r.status_code == 400 and "Upload the National ID card as a photo" in r.text


def test_several_purposes_and_training_programmes(client):
    r = _start(client, "train@test.jm")
    data = {**BAKER, "funding_purposes": ["training", "receivables", "rebuild"], "csrf_token": csrf(r.text)}
    r = client.post("/business", data=data)
    assert "/matches" in str(r.url), r.text[:800]
    assert "HEART/NSTA Trust MSME Programme" in r.text
    assert "JSIF community enterprise grants" in r.text
    page = client.get("/business")
    for k in ("training", "receivables", "rebuild"):
        assert f'value="{k}" checked' in page.text


def test_purpose_required(client):
    r = _start(client, "nopurpose@test.jm")
    data = {k: v for k, v in BAKER.items() if k != "funding_purposes"}
    r = client.post("/business", data={**data, "csrf_token": csrf(r.text)})
    assert r.status_code == 400 and "at least one thing the money is for" in r.text


def test_home_tiles_preselect_purpose(client):
    home = client.get("/")
    assert "/register?for=training" in home.text and "Talk to a Fund Finder" in home.text and "https://wa.me/" in home.text
    page = client.get("/register?for=training")
    assert 'name="for" value="training"' in page.text
    r = client.post("/register", data={"full_name": "Tile Test", "email": "tile@test.jm", "password": "Tile-Pass-2026",
                                       "consent_account": "true", "for": "training"})
    assert r.url.path == "/business" and "for=training" in str(r.url)
    assert 'value="training" checked' in r.text and "We ticked" in r.text
    assert "We ticked" not in client.get("/business?for=nonsense").text

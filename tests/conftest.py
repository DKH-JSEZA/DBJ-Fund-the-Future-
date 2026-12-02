import os
import re
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["ANTHROPIC_API_KEY"] = ""  # tests use the offline FAQ mode
os.environ["APP_ENV"] = "test"
os.environ["FX_PROVIDER"] = "snapshot"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

Base.metadata.create_all(engine)
PW = "Strong-Pass-123"


def csrf(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "csrf token not found in page"
    return m.group(1)


@pytest.fixture
def client():
    with TestClient(app) as c:
        c.cookies.set("cur", "JMD")  # the tests type amounts in Jamaican dollars
        yield c


@pytest.fixture
def officer_client():
    with SessionLocal() as db:
        if not db.query(User).filter_by(email="off@test.jm").first():
            db.add(User(email="off@test.jm", full_name="Test Officer", role="officer", password_hash=hash_password(PW)))
            db.commit()
    with TestClient(app) as c:
        c.cookies.set("cur", "JMD")
        r = c.post("/login", data={"email": "off@test.jm", "password": PW})
        assert r.status_code == 200
        yield c


BAKER = {
    "name": "Sweet Bread Corner", "sector": "agro_processing", "parish": "St. Elizabeth",
    "registration_type": "sole_trader", "business_model": "b2c", "description": "Bakery",
    "trn": "123-456-789", "years_operating": "6", "employees": "4", "annual_revenue": "9,600,000",
    "monthly_inflow": "850000", "monthly_outflow": "560000", "existing_debt_monthly": "0",
    "credit_history": "limited", "collateral_value": "300000", "tax_compliant": "on",
    "jamaican_owned_pct": "100", "women_owned": "on", "hurricane_affected": "on",
    "damage_estimate": "3200000", "funding_need": "2500000", "funding_purposes": ["rebuild", "equipment"],
}


def register(c, email, business=BAKER):
    r = c.post("/register", data={"full_name": "Marcia Thompson", "email": email, "password": PW,
                                  "consent_account": "true", "consent_share": "true"})
    assert r.status_code == 200 and "/business" in str(r.url)
    r = c.post("/business", data={**business, "csrf_token": csrf(r.text)})
    assert r.status_code == 200 and "/matches" in str(r.url), r.text[:500]
    return r

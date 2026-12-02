"""Create staff accounts and (outside production) a demo client.

Usage:
  python -m scripts.seed                      # demo data for local / staging
  python -m scripts.seed --officer EMAIL NAME # create a facilitation officer (prompts for password)
  python -m scripts.seed --admin EMAIL NAME   # create an admin (prompts for password)
"""
import getpass
import sys

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Business, Consent, User
from app.security import encrypt_field, find_user_by_email, hash_password, password_problems
from app.services.wallet import get_or_create_wallet

DEMO_PASSWORD = "Demo-Pass-2026"


def create_staff(role: str, email: str, name: str) -> None:
    pw = getpass.getpass(f"Password for {email}: ")
    if password_problems(pw):
        sys.exit("Password too weak: " + " ".join(password_problems(pw)))
    with SessionLocal() as db:
        if find_user_by_email(db, email):
            sys.exit("That email already exists.")
        db.add(User(email=email.lower(), full_name=name, role=role, password_hash=hash_password(pw)))
        db.commit()
    print(f"Created {role} {email}")


def seed_demo() -> None:
    if get_settings().is_production:
        sys.exit("Refusing to create demo accounts in production.")
    with SessionLocal() as db:
        def user(email, name, role):
            u = find_user_by_email(db, email)
            if not u:
                u = User(email=email, full_name=name, role=role, password_hash=hash_password(DEMO_PASSWORD))
                db.add(u)
                db.flush()
            return u
        user("admin@dbj.demo", "Andre Campbell", "admin")
        user("officer@dbj.demo", "Simone Reid", "officer")
        marcia = user("marcia@bakery.demo", "Marcia Thompson", "client")
        if not db.scalar(select(Business).where(Business.owner_id == marcia.id)):
            db.add(Consent(user_id=marcia.id, purpose="account", policy_version="2026-12"))
            db.add(Business(
                owner_id=marcia.id, name="Sweet Bread Corner Bakery", trn_encrypted=encrypt_field("123456789"),
                registration_type="sole_trader", business_model="b2c", sector="agro_processing", parish="St. Elizabeth",
                description="Family bakery in Santa Cruz making hardo bread, bulla and pastries for shops and walk-in customers.",
                years_operating=6, employees=4, annual_revenue_cents=9_600_000_00,
                monthly_inflow_cents=850_000_00, monthly_outflow_cents=560_000_00, existing_debt_monthly_cents=0,
                collateral_value_cents=300_000_00, credit_history="limited", tax_compliant=True, women_owned=True,
                digital_payments=True, hurricane_affected=True, damage_estimate_cents=3_200_000_00,
                funding_need_cents=2_500_000_00, funding_purpose="rebuild"))
        get_or_create_wallet(db, marcia)
        db.commit()
    print("Demo accounts (password: %s):" % DEMO_PASSWORD)
    print("  client  marcia@bakery.demo   (the St. Elizabeth baker)")
    print("  officer officer@dbj.demo")
    print("  admin   admin@dbj.demo")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("--officer", "--admin"):
        create_staff(sys.argv[1][2:], sys.argv[2], sys.argv[3])
    else:
        seed_demo()

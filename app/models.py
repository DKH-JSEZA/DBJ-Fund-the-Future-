"""Database models.

Conventions
- Primary keys are random UUID strings (safe to expose in URLs, no enumeration).
- Money is stored as integer minor units (cents) in BigInteger columns. Never floats.
- Sensitive identifiers (TRN, bank account numbers) are stored encrypted (see app/security.py).
- Wallet balances are never stored: they are derived from the append-only ledger.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="client")  # client | officer | admin
    locale: Mapped[str] = mapped_column(String(8), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    business: Mapped["Business | None"] = relationship(back_populates="owner", uselist=False)
    wallet: Mapped["Wallet | None"] = relationship(back_populates="user", uselist=False)


class UserSession(Base):
    """Server-side session. Only a SHA-256 hash of the cookie token is stored."""
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256(token)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))


class Consent(Base):
    """Record of consent under the Data Protection Act, 2020 (Jamaica)."""
    __tablename__ = "consents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(64))  # e.g. account, credit_check, share_with_lenders
    policy_version: Mapped[str] = mapped_column(String(20))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    trn_encrypted: Mapped[str | None] = mapped_column(Text)  # Taxpayer Registration Number, encrypted
    # National Identification System (NIDS). Either the number is typed in or a photo of the card is uploaded.
    # A verified NIDS ID replaces the separate ID, address and TRN documents lenders would otherwise ask for.
    nin_encrypted: Mapped[str | None] = mapped_column(Text)  # National Identification Number, encrypted
    nids_status: Mapped[str] = mapped_column(String(16), default="none", server_default="none")  # none|verified|failed
    nids_method: Mapped[str | None] = mapped_column(String(16))  # number|card
    nids_reference: Mapped[str | None] = mapped_column(String(64))
    nids_upload_path: Mapped[str | None] = mapped_column(String(255))  # encrypted file on disk
    registration_type: Mapped[str] = mapped_column(String(32), default="sole_trader")  # sole_trader|partnership|company|cooperative|unregistered
    business_model: Mapped[str] = mapped_column(String(32), default="b2c")  # b2c|b2b|mixed|export|social_enterprise
    description: Mapped[str] = mapped_column(Text, default="")
    sector: Mapped[str] = mapped_column(String(40))
    parish: Mapped[str] = mapped_column(String(40))
    # Where the business is: a pin on the map and/or directions by landmark (common in Jamaica)
    location_lat: Mapped[float | None] = mapped_column(Float)
    location_lng: Mapped[float | None] = mapped_column(Float)
    location_note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    years_operating: Mapped[float] = mapped_column(Float, default=0)
    employees: Mapped[int] = mapped_column(Integer, default=1)
    annual_revenue_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    monthly_inflow_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    monthly_outflow_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    existing_debt_monthly_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    collateral_value_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    credit_history: Mapped[str] = mapped_column(String(16), default="none")  # good|limited|none|adverse
    tax_compliant: Mapped[bool] = mapped_column(Boolean, default=False)
    jamaican_owned_pct: Mapped[int] = mapped_column(Integer, default=100)
    women_owned: Mapped[bool] = mapped_column(Boolean, default=False)
    youth_owned: Mapped[bool] = mapped_column(Boolean, default=False)
    exporter: Mapped[bool] = mapped_column(Boolean, default=False)
    digital_payments: Mapped[bool] = mapped_column(Boolean, default=False)
    hurricane_affected: Mapped[bool] = mapped_column(Boolean, default=False)
    damage_estimate_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    funding_need_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    funding_purpose: Mapped[str] = mapped_column(String(32), default="working_capital")  # the first one chosen
    funding_purposes: Mapped[list | None] = mapped_column(JSON)  # everything the money is for (multi-select)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    owner: Mapped[User] = relationship(back_populates="business")


class FitAssessment(Base):
    __tablename__ = "fit_assessments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    size_class: Mapped[str] = mapped_column(String(16))
    readiness_score: Mapped[int] = mapped_column(Integer)
    risk_grade: Mapped[str] = mapped_column(String(2))
    factors: Mapped[list] = mapped_column(JSON, default=list)
    matches: Mapped[list] = mapped_column(JSON, default=list)
    rules_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    programme_id: Mapped[str] = mapped_column(String(64))
    programme_name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16), default="loan")  # loan | grant
    lender: Mapped[str] = mapped_column(String(120))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    tenor_months: Mapped[int] = mapped_column(Integer, default=0)
    moratorium_months: Mapped[int] = mapped_column(Integer, default=0)
    rate_pct: Mapped[float] = mapped_column(Float, default=0)
    guarantee_pct: Mapped[int] = mapped_column(Integer, default=0)
    purpose: Mapped[str] = mapped_column(Text, default="")
    payout_account_encrypted: Mapped[str | None] = mapped_column(Text)
    # submitted -> under_review -> approved | referred | declined ; approved -> disbursed
    status: Mapped[str] = mapped_column(String(20), default="submitted", index=True)
    risk_grade: Mapped[str | None] = mapped_column(String(2))
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(64))  # "system" or officer user id
    loan_account_ref: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_tier: Mapped[str | None] = mapped_column(String(20))  # from approval_tiers in scoring.yaml
    decision_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disbursed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Wallet(Base):
    __tablename__ = "wallets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    currency: Mapped[str] = mapped_column(String(3), default="JMD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="wallet")
    entries: Mapped[list["WalletEntry"]] = relationship(back_populates="wallet", order_by="WalletEntry.created_at.desc()")


class WalletEntry(Base):
    """Append-only ledger line. Positive = money in, negative = money out."""
    __tablename__ = "wallet_entries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    wallet_id: Mapped[str] = mapped_column(ForeignKey("wallets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # disbursement|grant|transfer_out|supplier_payment|repayment|fee
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(String(255))
    counterparty: Mapped[str | None] = mapped_column(String(200))
    external_ref: Mapped[str | None] = mapped_column(String(64))
    application_id: Mapped[str | None] = mapped_column(ForeignKey("applications.id"))
    status: Mapped[str] = mapped_column(String(16), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    wallet: Mapped[Wallet] = relationship(back_populates="entries")


class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | assigned | resolved
    assigned_officer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant | officer | system
    author_id: Mapped[str | None] = mapped_column(String(36))
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    actor_id: Mapped[str | None] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(36))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

"""NIDS (National Identification System) on the Fit form.

The applicant either types their National Identification Number or uploads a photo of the card.
Once NIDS confirms it, the applicant needs no other documents to apply: NIDS covers identity,
address and the linked TRN. Card photos are stored encrypted, never in the database."""
import re
from pathlib import Path

from app.config import get_settings
from app.integrations import registry
from app.models import Business, User
from app.rules.engine import RulePack
from app.security import _fernet, decrypt_field, encrypt_field

ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}


def clean_nin(raw: str | None) -> str:
    return re.sub(r"[\s-]", "", raw or "")


def nin_valid(nin: str, rules: RulePack) -> bool:
    return bool(re.fullmatch(rules.reference.get("nids", {}).get("nin_pattern", r"^[0-9]{9,12}$"), nin))


def _store_upload(biz: Business, data: bytes) -> str:
    folder = Path(get_settings().upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{biz.id}-nids.bin"
    path.write_bytes(_fernet().encrypt(data))
    return str(path)


def delete_upload(biz: Business) -> None:
    if biz.nids_upload_path:
        Path(biz.nids_upload_path).unlink(missing_ok=True)
        biz.nids_upload_path = None


def apply(biz: Business, user: User, nin: str, upload: tuple[bytes, str] | None) -> list[str]:
    """Verify whichever NIDS evidence was given and update the business. Returns notes for the user."""
    provider = registry.nids()
    result = None
    if nin:
        result = provider.verify_number(nin, user.full_name)
        biz.nin_encrypted, biz.nids_method = encrypt_field(nin), "number"
    elif upload:
        data, ctype = upload
        result = provider.verify_card(data, ctype, user.full_name)
        delete_upload(biz)
        biz.nids_upload_path, biz.nids_method = _store_upload(biz, data), "card"
    if result is None:
        return []
    biz.nids_status, biz.nids_reference = ("verified" if result.verified else "failed"), result.reference
    if result.verified and result.linked_trn and not decrypt_field(biz.trn_encrypted):
        biz.trn_encrypted = encrypt_field(result.linked_trn)
    return result.notes


def documents_needed(biz: Business | None, documents: list[str], rules: RulePack) -> list[str]:
    """What the applicant still has to send. A verified NIDS ID waives them all (configurable)."""
    cfg = rules.reference.get("nids", {})
    if biz is not None and biz.nids_status == "verified":
        if cfg.get("waives_documents", True):
            return []
        return [d for d in documents if d not in cfg.get("covers", [])]
    return documents

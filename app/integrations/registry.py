"""Selects the adapter for each integration from settings. To add a real adapter:
1. implement the Protocol from base.py in a new module,
2. register it in the dictionary below,
3. set e.g. KYC_PROVIDER=<name> in the environment."""
from functools import lru_cache

from app.config import get_settings
from app.integrations import mocks

_ADAPTERS = {
    "kyc": {"mock": mocks.MockKyc},
    "nids": {"mock": mocks.MockNids},
    "credit_bureau": {"mock": mocks.MockCreditBureau},
    "core_banking": {"mock": mocks.MockCoreBanking},
    "payments": {"mock": mocks.MockPaymentRail},
}


def _make(kind: str, name: str):
    try:
        return _ADAPTERS[kind][name]()
    except KeyError as e:
        raise RuntimeError(f"No {kind} adapter named {name!r}. Available: {list(_ADAPTERS[kind])}") from e


@lru_cache
def kyc():
    return _make("kyc", get_settings().kyc_provider)


@lru_cache
def nids():
    return _make("nids", get_settings().nids_provider)


@lru_cache
def credit_bureau():
    return _make("credit_bureau", get_settings().credit_bureau_provider)


@lru_cache
def core_banking():
    return _make("core_banking", get_settings().core_banking_provider)


@lru_cache
def payments():
    return _make("payments", get_settings().payments_provider)


def using_mocks() -> bool:
    s = get_settings()
    return "mock" in (s.kyc_provider, s.nids_provider, s.credit_bureau_provider, s.core_banking_provider, s.payments_provider)

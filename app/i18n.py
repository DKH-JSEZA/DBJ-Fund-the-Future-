"""Minimal i18n: JSON string tables per language, falling back to English.
Add a language by dropping app/locales/<code>.json. Missing keys fall back to English."""
import json
from functools import lru_cache
from pathlib import Path

LOCALES = {"en": "English", "jam": "Jamaican Patois", "es": "Español", "fr": "Français", "ht": "Haitian Creole"}
_DIR = Path(__file__).parent / "locales"


@lru_cache
def _table(code: str) -> dict:
    p = _DIR / f"{code}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def translator(code: str):
    code = code if code in LOCALES else "en"

    def t(key: str) -> str:
        return _table(code).get(key) or _table("en").get(key) or key
    return t

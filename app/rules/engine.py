"""Loads the country rule pack (YAML) and evaluates declarative eligibility conditions.

The rule pack is plain data so DBJ (or another country's development bank) can change
programmes without changing code. See config/countries/<code>/.
"""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings

OPS = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
    "lt": lambda a, b: a is not None and a < b,
    "lte": lambda a, b: a is not None and a <= b,
    "gt": lambda a, b: a is not None and a > b,
    "gte": lambda a, b: a is not None and a >= b,
    "is_true": lambda a, _b: bool(a) is True,
    "is_false": lambda a, _b: bool(a) is False,
    # true when a list field (e.g. funding_purposes) shares at least one value with the list given
    "any_in": lambda a, b: bool(set(a if isinstance(a, (list, tuple, set)) else [a]) & set(b)),
}


@dataclass
class ConditionResult:
    reason: str
    passed: bool
    hard: bool


@dataclass
class Evaluation:
    status: str  # eligible | likely | not_eligible
    met: list[str] = field(default_factory=list)
    unmet: list[str] = field(default_factory=list)
    soft_unmet: list[str] = field(default_factory=list)


def evaluate(conditions: list[dict], profile: dict[str, Any]) -> Evaluation:
    ev = Evaluation(status="eligible")
    for c in conditions or []:
        op = c["op"]
        if op not in OPS:
            raise ValueError(f"Unknown operator {op!r} in rule pack")
        passed = OPS[op](profile.get(c["field"]), c.get("value"))
        hard = c.get("hard", True)
        if passed:
            ev.met.append(c["reason"])
        elif hard:
            ev.unmet.append(c["reason"])
        else:
            ev.soft_unmet.append(c["reason"])
    if ev.unmet:
        ev.status = "not_eligible"
    elif ev.soft_unmet:
        ev.status = "likely"
    return ev


class RulePack:
    def __init__(self, directory: Path):
        self.directory = directory
        self.programmes_doc = self._load("programmes.yaml")
        self.scoring = self._load("scoring.yaml")
        self.reference = self._load("reference.yaml")
        self.faqs_doc = self._load("faqs.yaml")
        self.lenders = self._load("lenders.yaml")["lenders"]
        self._validate()

    def _load(self, name: str) -> dict:
        with open(self.directory / name, encoding="utf-8") as f:
            return yaml.safe_load(f)

    def _validate(self) -> None:
        ids = set()
        for p in self.programmes:
            for key in ("id", "name", "kind", "agency", "summary", "sources", "last_verified"):
                if key not in p:
                    raise ValueError(f"Programme {p.get('id', '?')} is missing {key!r}")
            if p["id"] in ids:
                raise ValueError(f"Duplicate programme id {p['id']}")
            ids.add(p["id"])
            for c in p.get("conditions", []):
                if c["op"] not in OPS:
                    raise ValueError(f"{p['id']}: unknown operator {c['op']}")
        if sum(self.scoring["weights"].values()) != 100:
            raise ValueError("scoring.yaml weights must add up to 100")

    @property
    def version(self) -> str:
        return f"{self.programmes_doc['version']}|{self.scoring['version']}"

    @property
    def programmes(self) -> list[dict]:
        return self.programmes_doc["programmes"]

    def programme(self, pid: str) -> dict | None:
        return next((p for p in self.programmes if p["id"] == pid), None)

    @property
    def faqs(self) -> list[dict]:
        return self.faqs_doc["faqs"]

    def lender(self, name: str) -> dict | None:
        return next((l for l in self.lenders if l["name"] == name), None)


@lru_cache
def get_rules() -> RulePack:
    return RulePack(get_settings().rules_dir)

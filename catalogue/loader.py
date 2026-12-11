"""Lecture du catalogue (format décrit dans catalogue/README.md)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, Field

from contracts.models import ConfigCandidate, Intent, IntentSpec, Property

CATALOGUE_DIR = Path(__file__).resolve().parent
INTENTS_DIR = CATALOGUE_DIR / "intents"
GOLD_DIR = CATALOGUE_DIR / "gold"


class Paraphrase(BaseModel):
    lang: Literal["fr", "en"]
    text: str


class Checker(BaseModel):
    fn: Literal["reachable", "isolated", "path_via"]
    src: str
    dst: str
    proto: Literal["icmp", "tcp", "udp"] = "icmp"
    port: Optional[int] = None
    via: Optional[str] = None


class GoldAnswer(BaseModel):
    status: Literal["clarify", "refuse"]
    question: Optional[str] = None
    reason: Optional[str] = None


class CatalogueEntry(BaseModel):
    id: str
    author: Literal["P1", "P2", "P3", "P4"]
    split: Literal["tune", "test"]
    category: Literal["reachability", "isolation", "waypoint", "preferred_path", "add_site"]
    expected: Literal["implement", "clarify", "refuse"]
    text: str
    lang: Literal["fr", "en"] = "fr"
    topology: str = "main"
    paraphrases: list[Paraphrase] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    gold_spec: Optional[dict[str, Any]] = None
    gold_configs: Optional[str] = None
    gold_answer: Optional[GoldAnswer] = None
    checkers: list[Checker] = Field(default_factory=list)

    # -- conversions vers les contrats ------------------------------------ #

    def variants(self) -> list[tuple[str, str]]:
        """(langue, texte) : texte d'origine puis paraphrases (indice = paraphrase)."""
        return [(self.lang, self.text)] + [(p.lang, p.text) for p in self.paraphrases]

    def intent(self, paraphrase: int = 0) -> Intent:
        lang, text = self.variants()[paraphrase]
        return Intent(
            id=self.id,
            text=text,
            lang=lang,
            category=self.category,
            expected=self.expected,
            topology=self.topology,
        )

    def spec(self) -> Optional[IntentSpec]:
        if self.gold_spec is None:
            return None
        props = [Property.model_validate(p) for p in self.gold_spec.get("properties", [])]
        return IntentSpec(intent_id=self.id, properties=props)

    def gold_folder(self) -> Optional[Path]:
        return CATALOGUE_DIR / self.gold_configs if self.gold_configs else None

    def candidate(self, base_version: str = "") -> Optional[ConfigCandidate]:
        folder = self.gold_folder()
        if folder is None:
            return None
        configs = {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.conf"))}
        return ConfigCandidate(intent_id=self.id, base_version=base_version, configs=configs)


def load_entry(path: Path) -> CatalogueEntry:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return CatalogueEntry.model_validate(data)


@lru_cache(maxsize=1)
def _load_all_cached() -> tuple[CatalogueEntry, ...]:
    return tuple(load_entry(p) for p in sorted(INTENTS_DIR.glob("I*.yaml")))


def load_all(split: Optional[str] = None) -> list[CatalogueEntry]:
    entries = list(_load_all_cached())
    if split is not None:
        entries = [e for e in entries if e.split == split]
    return entries


def get(intent_id: str) -> CatalogueEntry:
    for e in load_all():
        if e.id == intent_id:
            return e
    raise KeyError(f"intention absente du catalogue : {intent_id}")


def splits() -> dict[str, list[str]]:
    data = yaml.safe_load((CATALOGUE_DIR / "splits.yaml").read_text(encoding="utf-8"))
    return {"tune": list(data.get("tune", [])), "test": list(data.get("test", []))}

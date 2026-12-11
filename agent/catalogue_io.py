"""Lecture des intentions du catalogue (format de catalogue/intents/*.yaml)."""

from __future__ import annotations

from pathlib import Path

import yaml

from contracts import ConfigCandidate, Intent


def load_intents(directory: Path) -> dict[str, Intent]:
    intents = {}
    for path in sorted(Path(directory).glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        intent = Intent(**raw)
        intents[intent.id] = intent
    return intents


def gold_candidate(intent: Intent, catalogue_dir: Path) -> ConfigCandidate | None:
    """Solution de référence d'une intention (dossier gold/<id>/ à côté de intents/)."""
    if not intent.gold_configs:
        return None
    folder = Path(catalogue_dir).parent / intent.gold_configs
    files = {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.conf"))}
    return ConfigCandidate(files=files) if files else None


def intent_text(intent: Intent, paraphrase: int) -> str:
    """Texte 0 = énoncé original ; 1..n = paraphrases du catalogue."""
    if paraphrase and paraphrase <= len(intent.paraphrases):
        return intent.paraphrases[paraphrase - 1]["text"]
    return intent.text

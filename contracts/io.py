"""Échanges sur disque entre modules.

Le « diff validé » transmis par la partie C à la partie A est un dossier de
fichiers texte FRR : un fichier <routeur>.conf complet par routeur modifié.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from contracts.models import ConfigCandidate, TelemetrySample

M = TypeVar("M", bound=BaseModel)


def write_candidate(cand: ConfigCandidate, directory: Path) -> Path:
    """Écrit la candidate dans `directory` (un fichier par routeur) et la renvoie."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.conf"):
        old.unlink()
    for router, text in sorted(cand.configs.items()):
        (directory / f"{router}.conf").write_text(_ensure_newline(text), encoding="utf-8")
    meta = {"intent_id": cand.intent_id, "base_version": cand.base_version}
    (directory / "candidate.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return directory


def read_candidate(path: Path) -> ConfigCandidate:
    """Lit un dossier de candidate, ou un fichier unique <routeur>.conf."""
    path = Path(path)
    if path.is_file():
        return ConfigCandidate(
            intent_id="", base_version="", configs={path.stem: path.read_text(encoding="utf-8")}
        )
    if not path.is_dir():
        raise FileNotFoundError(f"candidate introuvable : {path}")
    configs = {p.stem: p.read_text(encoding="utf-8") for p in sorted(path.glob("*.conf"))}
    meta_file = path / "candidate.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    return ConfigCandidate(
        intent_id=meta.get("intent_id", ""),
        base_version=meta.get("base_version", ""),
        configs=configs,
    )


def append_jsonl(path: Path, model: BaseModel) -> None:
    """Ajoute une ligne complète au fichier JSONL (jamais de ligne partielle)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = model.model_dump_json() + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()


def read_jsonl(path: Path, model: type[M]) -> Iterator[M]:
    path = Path(path)
    if not path.exists():
        return
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield model.model_validate_json(line)


def read_telemetry(path: Path) -> list[TelemetrySample]:
    return list(read_jsonl(path, TelemetrySample))


def _ensure_newline(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"

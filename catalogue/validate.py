"""Validation du catalogue d'intentions (« make catalogue », lancée aussi par la CI).

Vérifie, pour chaque fichier ``catalogue/intents/INNN.yaml`` :

1. le schéma (lecture par ``contracts.Intent``, champs obligatoires, identifiant
   égal au nom du fichier, auteur, catégorie, paraphrases dont une en anglais) ;
2. la cohérence avec ``splits.yaml`` (chaque intention dans exactement un
   ensemble, et le même que son champ ``split``) ;
3. pour une intention ``implement`` : la solution de référence existe, passe le
   vérificateur statique, et la spécification n'est PAS déjà vraie sur le réseau
   de base (sinon l'intention ne teste rien) ;
4. pour ``clarify``/``refuse`` : une réponse attendue ``gold_answer`` ;
5. des checkers connus, dont au moins un positif et un négatif pour ``implement``.

Une intention listée dans ``splits.yaml`` mais pas encore écrite n'est qu'un
avertissement : chaque membre ajoute ses intentions dans sa propre PR.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from agent.catalogue_io import gold_candidate
from agent.settings import load_settings
from contracts import ConfigCandidate, Intent
from verifier import get_verifier

CATALOGUE = Path(__file__).resolve().parent
INTENTS = CATALOGUE / "intents"
SPLITS = CATALOGUE / "splits.yaml"
AUTHORS = {"P1", "P2", "P3", "P4"}
CATEGORIES = {"reachability", "isolation", "waypoint", "preferred_path", "add_site"}
CHECKERS = {"reachable", "isolated", "path_via"}
POSITIVE, NEGATIVE = {"reachable", "path_via"}, {"isolated"}


def load_splits(path: Path = SPLITS) -> dict[str, str]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    owner: dict[str, str] = {}
    for split in ("tune", "test"):
        for intent_id in raw.get(split, []):
            if intent_id in owner:
                raise ValueError(f"{intent_id} est à la fois dans {owner[intent_id]} et {split}")
            owner[intent_id] = split
    return owner


def check_intent(path: Path, splits: dict[str, str], base_dir: Path, verifier) -> list[str]:
    errors: list[str] = []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        intent = Intent(**raw)
    except ValidationError as exc:
        return [f"schéma invalide : {exc.errors()[0]['msg']}"]

    if not re.fullmatch(r"I\d{3}", intent.id) or intent.id != path.stem:
        errors.append(f"identifiant {intent.id!r} différent du nom de fichier {path.stem!r}")
    if raw.get("author") not in AUTHORS:
        errors.append(f"auteur absent ou inconnu : {raw.get('author')!r}")
    if intent.category not in CATEGORIES:
        errors.append(f"catégorie inconnue : {intent.category!r}")
    if splits.get(intent.id) != intent.split:
        errors.append(f"split {intent.split!r} différent de splits.yaml ({splits.get(intent.id)!r})")
    if len(intent.paraphrases) < 2 or not any(p.get("lang") == "en" for p in intent.paraphrases):
        errors.append("au moins deux paraphrases, dont une en anglais")

    kinds = {c.get("fn") for c in intent.checkers}
    if kinds - CHECKERS:
        errors.append(f"checker inconnu : {sorted(kinds - CHECKERS)}")

    if intent.expected != "implement":
        if not intent.gold_answer or intent.gold_answer.get("status") != intent.expected:
            errors.append(f"gold_answer avec status: {intent.expected} attendu")
        return errors

    if not (kinds & POSITIVE and kinds & NEGATIVE) and intent.category == "isolation":
        errors.append("une isolation demande au moins un checker positif et un négatif")
    if not kinds & POSITIVE:
        errors.append("au moins un checker positif (reachable ou path_via)")
    if intent.gold_spec is None or not intent.gold_spec.properties:
        return errors + ["gold_spec obligatoire pour une intention implement"]
    candidate = gold_candidate(intent, INTENTS)
    if candidate is None:
        return errors + [f"solution de référence introuvable : catalogue/{intent.gold_configs}"]

    report = verifier.verify(intent.gold_spec, candidate, base_dir, intent_id=intent.id)
    if report.status != "pass":
        failed = [p.counterexample for p in report.properties if not p.satisfied]
        errors.append(
            f"la référence ne passe pas le vérificateur : {report.message or failed or report.invariants_violated}"
        )
    # mêmes routeurs que la référence, mais sans aucune modification
    unchanged = ConfigCandidate(
        files={r: (base_dir / f"{r}.conf").read_text(encoding="utf-8") for r in candidate.files}
    )
    if verifier.verify(intent.gold_spec, unchanged, base_dir, intent_id=intent.id).status == "pass":
        errors.append("la spécification est déjà vraie sur le réseau de base (intention triviale)")
    return errors


def main() -> int:
    settings = load_settings()
    verifier = get_verifier("static")
    splits = load_splits()
    paths = sorted(INTENTS.glob("*.yaml"))
    failures = 0
    for path in paths:
        errors = check_intent(path, splits, settings.base_dir, verifier)
        if errors:
            failures += 1
            for err in errors:
                print(f"ÉCHEC {path.stem} : {err}")
    missing = sorted(set(splits) - {p.stem for p in paths})
    if missing:
        print(f"avertissement : pas encore écrites ({len(missing)}) : {' '.join(missing)}")
    print(
        f"catalogue : {len(paths) - failures}/{len(paths)} intentions valides (réseau de base : {settings.base_dir})"
    )
    return 1 if failures or not paths else 0


if __name__ == "__main__":
    sys.exit(main())

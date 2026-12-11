"""Validation du catalogue (interface I1), lancée par la CI à chaque ajout d'intention.

python -m catalogue.validate            # code de sortie 1 si une erreur est trouvée
"""

from __future__ import annotations

import sys

from catalogue.loader import INTENTS_DIR, load_all, splits
from netctl.model import Addressing, check_syntax


def validate() -> list[str]:
    errors: list[str] = []
    try:
        entries = load_all()
    except Exception as exc:  # erreur de schéma : on la rapporte telle quelle
        return [f"lecture du catalogue impossible : {exc}"]
    ids = [e.id for e in entries]
    if len(ids) != len(set(ids)):
        errors.append("identifiants en double")
    addressing = {t: Addressing.load(t) for t in {e.topology for e in entries}}
    for e in entries:
        where = f"{e.id} ({INTENTS_DIR.name}/{e.id}.yaml)"
        if not e.id.startswith("I") or len(e.id) != 4 or not e.id[1:].isdigit():
            errors.append(f"{where} : identifiant attendu de la forme I + 3 chiffres")
        if len(e.paraphrases) < 2:
            errors.append(f"{where} : au moins 2 paraphrases attendues (dont une en anglais)")
        if not any(p.lang == "en" for p in e.paraphrases) and e.lang != "en":
            errors.append(f"{where} : aucune paraphrase anglaise")
        known = addressing[e.topology]
        names = set(known.hosts) | set(known.networks) | set(known.routers)
        if e.expected == "implement":
            spec = None
            try:
                spec = e.spec()
            except Exception as exc:
                errors.append(f"{where} : gold_spec invalide : {exc}")
            if spec is None or not spec.properties:
                errors.append(f"{where} : gold_spec obligatoire pour une intention à réaliser")
            cand = e.candidate()
            if cand is None or not cand.configs:
                errors.append(f"{where} : configuration de référence absente")
            else:
                for router, text in cand.configs.items():
                    err = check_syntax(text)
                    if err:
                        errors.append(f"{where} : gold/{router}.conf : {err}")
            if not e.checkers:
                errors.append(f"{where} : au moins un vérificateur exécuté sur le réseau")
            if spec is not None:
                for p in spec.properties:
                    for name in (p.src, p.dst):
                        if not _known(name, names, known):
                            errors.append(f"{where} : nom inconnu dans gold_spec : {name}")
        else:
            if e.gold_answer is None or e.gold_answer.status != e.expected:
                errors.append(f"{where} : gold_answer.status doit valoir {e.expected}")
        for c in e.checkers:
            if c.src not in known.hosts:
                errors.append(f"{where} : un vérificateur part toujours d'un hôte ({c.src})")
            if c.fn == "path_via" and not c.via:
                errors.append(f"{where} : path_via exige le champ via")
        kinds = {c.fn for c in e.checkers}
        if e.expected == "implement" and not ({"reachable", "path_via"} & kinds and "isolated" in kinds):
            errors.append(f"{where} : au moins un vérificateur positif ET un négatif")
    sp = splits()
    if set(sp["tune"]) & set(sp["test"]):
        errors.append("splits.yaml : une intention est à la fois en réglage et en test")
    for e in entries:
        listed = "tune" if e.id in sp["tune"] else "test" if e.id in sp["test"] else None
        if listed != e.split:
            errors.append(f"{e.id} : split {e.split!r} différent de splits.yaml ({listed!r})")
    return errors


def _known(name: str, names: set[str], addressing: Addressing) -> bool:
    if name in names:
        return True
    try:
        addressing.resolve(name)
    except KeyError:
        return False
    return True


def main() -> int:
    errors = validate()
    for err in errors:
        print(f"ERREUR {err}")
    n = len(load_all()) if not errors else "?"
    print(f"catalogue : {n} intention(s), {len(errors)} erreur(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

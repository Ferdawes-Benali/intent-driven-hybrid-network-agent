"""Test de faisabilité Batfish sur les configurations FRR de base (plan §4.3, tâche 1).

    docker compose up -d batfish
    python -m verifier.batfish_feasibility

Affiche, pour chaque routeur, le statut d'analyse Batfish et les lignes non
reconnues, puis compare la joignabilité Batfish au moteur statique. Les
résultats alimentent docs/decisions/ADR-003-batfish.md.
"""

from __future__ import annotations

import sys

from netctl.model import Addressing, load_base_configs
from verifier.spec_to_queries import Query


def main() -> int:
    try:
        from verifier.batfish_session import BatfishEngine, BatfishUnavailableError
    except ImportError as exc:
        print(f"import impossible : {exc}")
        return 2
    base = load_base_configs()
    addressing = Addressing.load("main")
    try:
        engine = BatfishEngine(base, {}, addressing)
    except BatfishUnavailableError as exc:
        print(f"Batfish indisponible : {exc}")
        return 2
    except Exception as exc:
        print(f"connexion à Batfish impossible ({exc}) : lancer « docker compose up -d batfish »")
        return 2
    status = engine.bf.q.fileParseStatus().answer(snapshot=engine.base_name).frame()
    print(status.to_string())
    warnings = engine.bf.q.parseWarning().answer(snapshot=engine.base_name).frame()
    print(f"\n{len(warnings)} avertissement(s) d'analyse")
    if len(warnings):
        print(warnings[["Filename", "Text"]].head(30).to_string())
    from verifier.static_backend import StaticEngine

    static = StaticEngine(base, {}, addressing)
    hosts = list(addressing.hosts)
    disagreements = 0
    for s in hosts:
        for d in hosts:
            if s == d:
                continue
            q = Query(index=0, kind="reachable", src=s, dst=d)
            a, _ = engine.check(q)
            b, _ = static.check(q)
            if a != b:
                disagreements += 1
                print(f"DÉSACCORD {s} -> {d} : batfish={a} statique={b}")
    parsed = (status.Status == "PASSED").sum()
    print(f"\n{parsed}/{len(status)} fichiers analysés sans erreur ; {disagreements} désaccord(s)")
    engine.close()
    return 0 if parsed == len(status) and disagreements == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

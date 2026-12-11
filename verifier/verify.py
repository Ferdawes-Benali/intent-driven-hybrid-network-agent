"""Point d'entrée de la vérification (modèle statique, sans Batfish).

Algorithme (rapport, section « Algorithme de vérification ») :
1. contrôle de périmètre ;
2. chargement de la base et construction du candidat (base + fichiers remplacés) ;
3. analyse syntaxique : une ligne non reconnue donne « fail » ;
4. évaluation de chaque propriété ;
5. évaluation des invariants ;
6. verdict « pass » ou « fail ». Une panne inattendue donne « error ».
"""

from __future__ import annotations

import time
from pathlib import Path

from contracts import ConfigCandidate, IntentSpec, PropertyResult, VerificationReport
from verifier.frr_parser import RouterConfig, load_directory, parse_config
from verifier.invariants import Invariant, load_invariants, violated_invariants
from verifier.model import NetworkModel, load_inventory
from verifier.properties import check_property
from verifier.scope import check_scope


class StaticVerifier:
    """Vérificateur rapide en Python pur, utilisé en CI et comme repli de Batfish."""

    name = "static"

    def __init__(self, invariants: list[Invariant] | None = None, inventory: dict | None = None) -> None:
        self.invariants = load_invariants() if invariants is None else invariants
        self.inventory = load_inventory() if inventory is None else inventory
        self._base_cache: dict[Path, dict[str, RouterConfig]] = {}

    def _base(self, base_dir: Path) -> dict[str, RouterConfig]:
        key = base_dir.resolve()
        if key not in self._base_cache:
            self._base_cache[key] = load_directory(base_dir)
        return self._base_cache[key]

    def verify(
        self,
        spec: IntentSpec,
        candidate: ConfigCandidate,
        base_dir: Path,
        intent_id: str = "",
        base_version: str = "",
    ) -> VerificationReport:
        start = time.perf_counter()
        try:
            report = self._verify(spec, candidate, Path(base_dir), intent_id, base_version)
        except Exception as exc:  # une panne ne doit jamais laisser passer la candidate
            report = VerificationReport(
                intent_id=intent_id, status="error", message=f"{type(exc).__name__}: {exc}"
            )
        report.latency_ms = int((time.perf_counter() - start) * 1000)
        return report

    def _verify(
        self, spec: IntentSpec, candidate: ConfigCandidate, base_dir: Path, intent_id: str, base_version: str
    ) -> VerificationReport:
        base_cfgs = self._base(base_dir)
        if not base_cfgs:
            return VerificationReport(
                intent_id=intent_id, status="error", message=f"aucune configuration dans {base_dir}"
            )

        scope = check_scope(candidate, base_cfgs, base_version)
        if any(p.startswith("base obsolète") for p in scope):
            return VerificationReport(intent_id=intent_id, status="error", message="; ".join(scope))
        if scope:
            return _fail_all(intent_id, spec, "hors périmètre : " + "; ".join(scope))

        cand_cfgs = dict(base_cfgs)
        for router, text in candidate.files.items():
            cand_cfgs[router] = parse_config(text, name=router)
        issues = [i for r in candidate.files for i in cand_cfgs[r].issues]
        if issues:
            return _fail_all(intent_id, spec, "erreur d'analyse : " + issues[0])

        base_model = NetworkModel(base_cfgs, self.inventory)
        cand_model = NetworkModel(cand_cfgs, self.inventory)

        results = []
        for index, prop in enumerate(spec.properties):
            outcome = check_property(cand_model, base_model, prop)
            results.append(
                PropertyResult(
                    index=index, satisfied=outcome.satisfied, counterexample=outcome.counterexample
                )
            )
        violated = violated_invariants(cand_model, base_model, self.invariants)

        ok = all(r.satisfied for r in results) and not violated
        return VerificationReport(
            intent_id=intent_id,
            status="pass" if ok else "fail",
            properties=results,
            invariants_violated=[name for name, _ in violated],
            message="; ".join(f"{name} : {why}" for name, why in violated),
        )


def _fail_all(intent_id: str, spec: IntentSpec, reason: str) -> VerificationReport:
    props = [
        PropertyResult(index=i, satisfied=False, counterexample=reason) for i in range(len(spec.properties))
    ]
    if not props:
        props = [PropertyResult(index=0, satisfied=False, counterexample=reason)]
    return VerificationReport(intent_id=intent_id, status="fail", properties=props, message=reason)

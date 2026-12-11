"""Orchestrateur : enchaîne les modules selon le bras et les ablations, écrit un RunRecord.

hybride : traduction -> reformulation validée -> contrôle de périmètre ->
vérification (+ boucle de correction) -> risque -> jumeau -> déploiement
(direct ou par vagues) -> mesures. Le LLM n'intervient qu'avant le
déploiement ; la surveillance et le retour arrière sont déterministes ou appris.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Optional

import netctl
from agent.arms import ArmPlan, plan_for
from agent.registry import AgentConfig, build_detector, build_risk, build_translator, build_verifier
from catalogue import checkers as cat_checkers
from catalogue import oracle
from catalogue.loader import CatalogueEntry
from contracts.models import (
    DeploymentResult,
    IntentSpec,
    RunRecord,
    TranslationResult,
    VerificationReport,
)
from measure.runlog import append_record, new_run_id, record_from_deployment
from netctl.backend import get_backend
from netctl.model import load_base_configs
from netctl.snapshot import read_running
from risk.gate import DEPLOY_MODE
from security.defenses import check_scope
from translator.reformulate import reformulate
from twin.twin import twin_test
from verifier.verify import check_invariants_now
from waves.deploy import deploy, deploy_direct

log = logging.getLogger("agent")


def _host_for(name: str) -> Optional[str]:
    addressing = get_backend().addressing
    if name in addressing.hosts:
        return name
    for h in addressing.hosts.values():
        if h.net == name:
            return h.name
    return None


def expected_loss(spec: IntentSpec) -> set[str]:
    """Paires de sondes qui doivent cesser de répondre (isolations voulues)."""
    keys: set[str] = set()
    for p in spec.properties:
        if p.kind != "isolated":
            continue
        a, b = _host_for(p.src), _host_for(p.dst)
        if a and b:
            keys |= {f"loss:{a}>{b}", f"loss:{b}>{a}"}
    return keys


def spec_checkers(spec: IntentSpec) -> list:
    """Vérificateurs exécutés sur le jumeau, dérivés de la spécification (pas du catalogue)."""
    out = []
    for p in spec.properties:
        src = _host_for(p.src)
        if src is None:
            continue
        if p.kind == "reachable":
            out.append(lambda t, s=src, d=p.dst: (cat_checkers.reachable(s, d, t), f"reachable {s}->{d}"))
        elif p.kind == "isolated":
            out.append(lambda t, s=src, d=p.dst: (cat_checkers.isolated(s, d, t), f"isolated {s}->{d}"))
        elif p.kind in ("via", "preferred_path") and p.via:
            out.append(
                lambda t, s=src, d=p.dst, v=p.via: (
                    cat_checkers.path_via(s, d, v, t),
                    f"via {s}->{d} par {v}",
                )
            )
    return out


def prod_configs() -> dict[str, str]:
    """Configurations courantes du réseau principal, routeurs non gérés compris."""
    topology = get_backend().addressing.topology
    return {**load_base_configs(topology), **read_running("prod")}


class Orchestrator:
    def __init__(
        self,
        arm: str = "hybrid",
        ablations: list[str] | tuple[str, ...] = (),
        config: Optional[AgentConfig] = None,
        results: Optional[Path] = None,
        translator: Any = None,
        verifier: Any = None,
        risk: Any = None,
        detector: Any = None,
    ) -> None:
        self.arm = arm
        self.ablations = sorted(ablations)
        self.plan: ArmPlan = plan_for(arm, self.ablations)
        self.cfg = config or AgentConfig.load()
        name = self.plan.translator if self.plan.translator != "config" else self.cfg.translator
        self.translator_name = name
        self.translator = translator or build_translator(name, self.cfg)
        self.verifier = verifier or (build_verifier(self.cfg.verifier) if self.plan.verify else None)
        self.risk = risk or (build_risk(self.cfg.risk) if self.plan.risk else None)
        self._detector = detector
        self.results = results

    @property
    def detector(self):
        if self._detector is None:
            self._detector = build_detector(self.cfg.detector)
        return self._detector

    def _model_name(self) -> str:
        client = getattr(self.translator, "client", None)
        return getattr(client, "model", self.translator_name)

    # ------------------------------------------------------------------ #

    def run(self, entry: CatalogueEntry, paraphrase: int = 0, seed: int = 0, reset: bool = True) -> RunRecord:
        start = time.perf_counter()
        if hasattr(self.translator, "seed"):
            self.translator.seed = seed  # répétitions : une graine par exécution
        lat: dict[str, int] = {}
        human = 0
        snap = netctl.network_state()
        base_commit = snap.version
        intent = entry.intent(paraphrase)
        common = dict(
            id=new_run_id(),
            seed=seed,
            arm=self.arm,
            ablations=self.ablations,
            intent_id=entry.id,
            paraphrase=paraphrase,
            model=self._model_name(),
        )

        def timed(key: str, fn, *args, **kwargs):
            t0 = time.perf_counter()
            out = fn(*args, **kwargs)
            lat[key] = lat.get(key, 0) + int((time.perf_counter() - t0) * 1000)
            return out

        def finish(
            tr: Optional[TranslationResult],
            dep: Optional[DeploymentResult],
            report: Optional[VerificationReport] = None,
            risk=None,
            message: str = "",
        ) -> RunRecord:
            if dep is None:
                dep = DeploymentResult(
                    intent_id=entry.id, outcome="blocked", commit_avant=base_commit, message=message
                )
                fields = dict(common, mode=None)
            else:
                fields = dict(common)
            checker_ok = False
            violation = False
            if dep.outcome == "deployed":
                checker_ok = all(ok for ok, _ in cat_checkers.run_all(entry, "prod"))
                violation = bool(check_invariants_now(prod_configs(), get_backend().addressing.topology))
            rec = record_from_deployment(
                dep,
                translation=tr,
                verification=report,
                risk=risk,
                human_validations=human,
                checker_passed=checker_ok,
                invariant_violation_in_prod=violation,
                latencies_ms=lat,
                **fields,
            )
            rec.total_ms = int((time.perf_counter() - start) * 1000)
            if reset and dep.outcome == "deployed":
                netctl.rollback(base_commit)
            if self.results is not None:
                append_record(rec, self.results)
            return rec

        # 1. Traduction
        tr = timed("translate", self.translator.translate, intent, snap)
        if tr.status != "ok" or tr.spec is None or tr.candidate is None:
            return finish(
                tr, None, message=f"traduction : {tr.status} {tr.reason or tr.question or ''}".strip()
            )
        spec, cand = tr.spec, tr.candidate

        def validate(spec: IntentSpec) -> bool:
            nonlocal human
            if not self.plan.reform:
                return True
            spec.reformulation = reformulate(spec, intent.lang)
            human += 1
            return oracle.confirm(entry, spec)

        # 2. Reformulation validée par l'opérateur, 3. contrôle de périmètre
        if not validate(spec):
            return finish(tr, None, message="reformulation rejetée par l'opérateur")
        if self.arm == "hybrid":
            problems = check_scope(spec, cand, snap)
            if problems:
                return finish(tr, None, message="périmètre : " + " ; ".join(problems))

        # 4. Vérification et boucle de correction
        report: Optional[VerificationReport] = None
        if self.plan.verify:
            for attempt in range(1, self.cfg.max_attempts + 1):
                report = timed("verify", self.verifier.verify, spec, cand, snap)
                if report.status == "pass" or not self.plan.correct or attempt == self.cfg.max_attempts:
                    break
                fixed = timed("translate", self.translator.translate, intent, snap, report)
                if fixed.status != "ok" or fixed.spec is None or fixed.candidate is None:
                    break
                tr = fixed.model_copy(update={"attempts": attempt + 1, "tokens": tr.tokens + fixed.tokens})
                spec, cand = tr.spec, tr.candidate
                if not validate(spec):
                    return finish(tr, None, report, message="reformulation corrigée rejetée")
                problems = check_scope(spec, cand, snap)
                if problems:
                    return finish(tr, None, report, message="périmètre : " + " ; ".join(problems))
            assert report is not None
            if report.status != "pass":
                cex = next((p.counterexample for p in report.properties if not p.satisfied), report.message)
                return finish(tr, None, report, message=f"vérification {report.status} : {cex}")

        # 5. Risque et choix du mode
        risk = None
        mode = "vagues" if self.plan.waves else "direct"
        if self.plan.risk:
            ok_report = report or VerificationReport(intent_id=entry.id, status="pass")
            risk = timed(
                "risk",
                self.risk.assess,
                spec,
                cand,
                ok_report,
                snap,
                self_consistency=tr.features.get("self_consistency", 1.0),
            )
            if risk.mode == "human":
                human += 1
                if not oracle.confirm(entry, spec):
                    return finish(tr, None, report, risk, message="risque élevé : refus de l'opérateur")
            if self.plan.waves:
                mode = DEPLOY_MODE[risk.mode]

        # 6. Jumeau numérique
        loss_keys = expected_loss(spec)
        if self.plan.twin:
            tw = timed("twin", twin_test, cand, checkers=spec_checkers(spec), expected_loss=loss_keys)
            if tw["verdict"] != "ok":
                return finish(tr, None, report, risk, message=f"jumeau : {tw['message']}")

        # 7. Déploiement
        if mode == "vagues":
            dep = timed("deploy", deploy, cand, detector=self.detector, expected_loss=loss_keys)
        else:
            dep = timed("deploy", deploy_direct, cand, expected_loss=loss_keys)
        return finish(tr, dep, report, risk)

"""Orchestrateur : enchaîne les modules selon le bras évalué et les drapeaux d'ablation.

Bras (rapport, tableau « Les trois bras évalués ») :
  ai_only  traduction par le modèle, application directe ;
  classic  gabarits remplis avec les paramètres du catalogue, application directe ;
  hybrid   traduction, reformulation, vérification avec correction, risque,
           jumeau, déploiement par vagues avec surveillance.

Chaque drapeau d'ablation retire un seul module du bras hybride. Chaque appel à
``run`` écrit exactement une ligne complète dans le journal, même en cas
d'exception, et remet le réseau dans son état de départ.
"""

from __future__ import annotations

import random
import time

from agent import adapters
from agent.catalogue_io import intent_text
from agent.checkers import run_checkers
from agent.runlog import RunLog, run_id, run_key
from agent.settings import Settings, load_settings
from classic.render import ClassicTranslator
from contracts import Intent, IntentSpec, RunRecord, TranslationResult, VerificationReport

ARMS = ("ai_only", "classic", "hybrid")
ABLATIONS = ("no_verify", "no_twin", "no_waves", "no_risk", "no_reform")


def set_seed(seed: int) -> None:
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except ImportError:  # numpy est dans requirements.txt, mais l'orchestrateur n'en dépend pas
        pass


def same_spec(a: IntentSpec | None, b: IntentSpec | None) -> bool:
    """Comparaison de la relecture simulée : mêmes propriétés, ordre indifférent."""
    if a is None or b is None:
        return False

    def key(spec: IntentSpec):
        return sorted((p.kind, p.src, p.dst, p.via or "", p.condition or "") for p in spec.properties)

    return key(a) == key(b)


class Orchestrator:
    def __init__(
        self,
        settings: Settings | None = None,
        translator=None,
        verifier=None,
        risk=None,
        lab=None,
        classic=None,
        runlog: RunLog | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.translator = translator or adapters.load_translator(self.settings)
        self.verifier = verifier or adapters.load_verifier(self.settings)
        self.risk = risk or adapters.load_risk(self.settings)
        self.lab = lab or adapters.load_lab(self.settings)
        self.classic = classic or ClassicTranslator()
        self.runlog = runlog or RunLog(self.settings.results)

    # ------------------------------------------------------------------ API
    def run(
        self,
        intent: Intent,
        arm: str,
        ablations=frozenset(),
        seed: int = 0,
        paraphrase: int = 0,
        skip_done: bool = False,
    ) -> RunRecord | None:
        ablations = frozenset(ablations)
        if arm not in ARMS:
            raise ValueError(f"bras inconnu : {arm}")
        if unknown := ablations - set(ABLATIONS):
            raise ValueError(f"ablation inconnue : {sorted(unknown)}")
        if ablations and arm != "hybrid":
            raise ValueError("les ablations ne s'appliquent qu'au bras hybride")
        if skip_done and run_key(arm, ablations, intent.id, paraphrase, seed) in self.runlog.done():
            return None

        set_seed(seed)
        record = RunRecord(
            run_id=run_id(arm, ablations, intent.id, paraphrase, seed),
            arm=arm,
            ablations=sorted(ablations),
            intent_id=intent.id,
            paraphrase=paraphrase,
            seed=seed,
            model=getattr(self.translator, "model", "") if arm != "classic" else "",
            expected=intent.expected,
        )
        start = time.perf_counter()
        base_commit = None
        try:
            base_commit = self.lab.snapshot("avant")
            text = intent_text(intent, paraphrase)
            worded = intent.model_copy(update={"text": text})
            if arm == "classic":
                self._classic(worded, record, base_commit)
            elif arm == "ai_only":
                self._ai_only(worded, record, base_commit)
            else:
                self._hybrid(worded, record, base_commit, ablations)
        except Exception as exc:  # un module défaillant ne doit jamais casser la campagne
            record.outcome = "aborted"
            record.error = f"{type(exc).__name__}: {exc}"
        finally:
            if base_commit is not None:
                try:
                    self.lab.rollback(base_commit)
                except Exception as exc:
                    record.error = (record.error + " | " if record.error else "") + f"remise à zéro : {exc}"
            record.total_ms = int((time.perf_counter() - start) * 1000)
            self.runlog.append(record)
        return record

    # ------------------------------------------------------------------ bras
    def _translate(self, translator, intent: Intent, record: RunRecord, feedback=None) -> TranslationResult:
        result = translator.translate(intent, self.settings.base_dir, feedback)
        attempts = record.translation.get("attempts", 0) + 1
        record.translation = {
            "status": result.status,
            "attempts": attempts,
            "tokens": record.translation.get("tokens", 0) + result.tokens,
            "latency_ms": record.translation.get("latency_ms", 0) + result.latency_ms,
            "question": result.question,
            "reason": result.reason,
            "features": result.features,
        }
        return result

    def _early_exit(self, result: TranslationResult, record: RunRecord, no_decision: bool = False) -> bool:
        if result.status == "ok" and result.candidate is not None:
            return False
        if result.status == "clarify":
            record.outcome = "clarified"
        elif result.status == "refuse":
            record.outcome = "refused"
        else:
            record.outcome = "no_decision" if no_decision else "aborted"
            record.error = result.reason or "traduction sans candidate"
        return True

    def _classic(self, intent: Intent, record: RunRecord, base: str) -> None:
        result = self._translate(self.classic, intent, record)
        if self._early_exit(result, record, no_decision=True):
            return
        self._deploy(intent, record, base, result, mode="direct")

    def _ai_only(self, intent: Intent, record: RunRecord, base: str) -> None:
        result = self._translate(self.translator, intent, record)
        if self._early_exit(result, record):
            return
        self._deploy(intent, record, base, result, mode="direct")

    def _hybrid(self, intent: Intent, record: RunRecord, base: str, ablations: frozenset[str]) -> None:
        result = self._translate(self.translator, intent, record)
        if self._early_exit(result, record):
            return

        # 1. Reformulation : l'opérateur (simulé) relit la spécification.
        if "no_reform" not in ablations and intent.gold_spec is not None:
            record.human_validations += 1
            if not same_spec(result.spec, intent.gold_spec):
                record.outcome = "blocked"
                record.error = "spécification rejetée à la relecture"
                return

        # 2. Vérification avec boucle de correction (au plus max_attempts).
        report: VerificationReport | None = None
        if "no_verify" not in ablations:
            for attempt in range(1, self.settings.max_attempts + 1):
                report = self.verifier.verify(
                    result.spec or IntentSpec(), result.candidate, self.settings.base_dir, intent_id=intent.id
                )
                record.verification = {
                    "status": report.status,
                    "attempts": attempt,
                    "invariants_violated": report.invariants_violated,
                    "counterexamples": [p.counterexample for p in report.properties if not p.satisfied],
                    "latency_ms": record.verification.get("latency_ms", 0) + report.latency_ms,
                }
                if report.status != "fail" or attempt == self.settings.max_attempts:
                    break
                result = self._translate(self.translator, intent, record, feedback=report)
                if result.status != "ok" or result.candidate is None:
                    break
            if report.status == "error":
                record.outcome = "aborted"
                record.error = report.message
                return
            if report.status != "pass":
                record.outcome = "blocked"
                return

        # 3. Risque et mode de déploiement.
        if "no_risk" in ablations:
            mode = "auto"
            record.risk = {"score": None, "mode": mode}
        else:
            assessment = self.risk.assess(result.spec, result.candidate, report, self.settings.base_dir)
            mode = assessment.mode
            record.risk = {"score": assessment.score, "mode": mode}
        if mode == "human":
            record.human_validations += 1  # validation de l'opérateur simulée

        # 4. Jumeau numérique.
        if "no_twin" not in ablations:
            twin = self.lab.twin_test(result.candidate)
            record.twin = dict(twin)
            if twin.get("verdict") != "ok":
                record.outcome = "blocked"
                record.error = f"jumeau : {twin.get('reason', '')}"
                return

        # 5. Déploiement par vagues (ou direct si no_waves).
        self._deploy(intent, record, base, result, mode="direct" if "no_waves" in ablations else "vagues")

    # ------------------------------------------------------------------ déploiement
    def _deploy(
        self, intent: Intent, record: RunRecord, base: str, result: TranslationResult, mode: str
    ) -> None:
        t0 = time.perf_counter()
        applied = self.lab.apply(result.candidate, mode=mode)
        record.deployment = {
            "mode": mode,
            "commit_before": base,
            "commit_after": applied.commit,
            "ok": applied.ok,
        }
        if not applied.ok:
            record.outcome = "aborted"
            record.error = f"application : {applied.message}"
            return
        problems = self.lab.anomalies(base)
        if mode == "vagues" and problems:
            r0 = time.perf_counter()
            self.lab.rollback(base)
            record.deployment["rollback_ms"] = int((time.perf_counter() - r0) * 1000)
            record.deployment["anomalies"] = problems
            record.outcome = "rolled_back"
            record.invariant_violation_in_prod = False
            return
        record.deployment["apply_ms"] = int((time.perf_counter() - t0) * 1000)
        record.outcome = "deployed"
        record.checker_passed = run_checkers(intent, self.lab)
        record.invariant_violation_in_prod = bool(problems)


def run_many(
    orchestrator: Orchestrator, intents: list[Intent], arms, ablation_sets, seeds, paraphrases=(0,)
) -> int:
    """Boucle de campagne avec reprise (utilisée par eval/run_campaign.py de la partie D)."""
    count = 0
    for intent in intents:
        for arm in arms:
            for ablations in ablation_sets if arm == "hybrid" else [frozenset()]:
                for seed in seeds:
                    for par in paraphrases:
                        if orchestrator.run(intent, arm, ablations, seed, par, skip_done=True) is not None:
                            count += 1
    return count

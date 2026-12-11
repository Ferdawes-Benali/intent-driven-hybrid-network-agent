"""Les trois bras de l'ablation et les drapeaux d'ablation par module."""

from __future__ import annotations

from dataclasses import dataclass

ARMS = ("ai_only", "classic", "hybrid")
ABLATIONS = ("no_verify", "no_twin", "no_waves", "no_risk", "no_reform")


@dataclass(frozen=True)
class ArmPlan:
    """Étapes actives pour une exécution."""

    translator: str  # nom du traducteur à utiliser (ou "config" : celui de config.yaml)
    reform: bool
    verify: bool
    correct: bool
    twin: bool
    risk: bool
    waves: bool


def plan_for(arm: str, ablations: list[str] | tuple[str, ...] = ()) -> ArmPlan:
    unknown = set(ablations) - set(ABLATIONS)
    if arm not in ARMS:
        raise ValueError(f"bras inconnu : {arm} (attendu : {', '.join(ARMS)})")
    if unknown:
        raise ValueError(f"ablations inconnues : {sorted(unknown)}")
    if arm == "ai_only":
        # Le LLM génère et applique : aucune vérification, déploiement direct.
        return ArmPlan(
            "config", reform=False, verify=False, correct=False, twin=False, risk=False, waves=False
        )
    if arm == "classic":
        # Gabarits remplis par l'opérateur, appliqués directement.
        return ArmPlan(
            "classic", reform=False, verify=False, correct=False, twin=False, risk=False, waves=False
        )
    abl = set(ablations)
    return ArmPlan(
        "config",
        reform="no_reform" not in abl,
        verify="no_verify" not in abl,
        correct="no_verify" not in abl,
        twin="no_twin" not in abl,
        risk="no_risk" not in abl,
        waves="no_waves" not in abl,
    )

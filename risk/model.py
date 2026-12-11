"""Prédicteur de risque appris (AGENT_RISK=model) : régression logistique ou gradient boosting, calibré.

Entraînement sur les mutations des intentions de RÉGLAGE uniquement ;
évaluation (AUROC, calibration) sur les mutations des intentions de TEST.

    python -m risk.model train --algo logreg
    python -m risk.model evaluate
"""

from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
from typing import Optional

import numpy as np
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from agent.settings import ROOT
from contracts import ConfigCandidate, IntentSpec, RiskAssessment, VerificationReport
from risk.features import compute, vector
from risk.gate import mode_for
from risk.rules import RuleRisk

ARTIFACT = ROOT / "var" / "risk" / "risk_model.pkl"


def _xy(rows: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    X = np.array([vector(r["features"]) for r in rows], dtype=float)
    y = np.array([r["label"] for r in rows], dtype=int)
    return X, y


def train(algo: str = "logreg", seed: int = 42, rows: Optional[list[dict]] = None):
    from risk.mutations import generate

    rows = rows if rows is not None else generate("tune", seed=seed)
    X, y = _xy(rows)
    if algo == "gboost":
        base = GradientBoostingClassifier(random_state=seed)
    else:
        base = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=seed))
    return CalibratedClassifierCV(base, cv=3, method="sigmoid").fit(X, y)


def evaluate(model, rows: Optional[list[dict]] = None, seed: int = 7) -> dict:
    from risk.mutations import generate

    rows = rows if rows is not None else generate("test", per_intent=15, seed=seed)
    X, y = _xy(rows)
    p = model.predict_proba(X)[:, 1]
    frac_pos, mean_pred = calibration_curve(y, p, n_bins=5, strategy="quantile")
    rules = RuleRisk()
    p_rules = np.array([rules.score(r["features"]) for r in rows])
    both = 0 < y.sum() < len(y)
    return {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "auroc": round(float(roc_auc_score(y, p)), 4) if both else None,
        "auroc_rules": round(float(roc_auc_score(y, p_rules)), 4) if both else None,
        "calibration": {"predit": mean_pred.round(3).tolist(), "observe": frac_pos.round(3).tolist()},
    }


def save(model, path: Path = ARTIFACT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        pickle.dump(model, fh)
    return path


def load(path: Path = ARTIFACT):
    with Path(path).open("rb") as fh:
        return pickle.load(fh)  # fichier produit localement par train()


class ModelRisk(RuleRisk):
    """Même interface que RuleRisk ; entraîne le modèle s'il n'est pas encore sauvegardé."""

    name = "model"

    def __init__(self, algo: str = "logreg", thresholds: dict[str, float] | None = None, model=None):
        super().__init__(thresholds)
        self.model = model
        if self.model is None and ARTIFACT.exists():
            self.model = load()
        if self.model is None:
            try:
                self.model = train(algo)
            except ValueError as exc:  # pas encore d'intentions de réglage dans le catalogue
                print(f"risque appris indisponible ({exc}) : repli sur les règles")

    def assess(
        self,
        spec: Optional[IntentSpec],
        cand: ConfigCandidate,
        report: Optional[VerificationReport] = None,
        snap=None,
    ) -> RiskAssessment:
        if self.model is None:
            return super().assess(spec, cand, report, snap)
        f = compute(spec, cand, self.base(snap), report)
        score = float(self.model.predict_proba(np.array([vector(f)]))[0, 1])
        if report is None:
            score += 0.3
        elif report.status != "pass":
            score = 1.0
        score = round(min(1.0, max(0.0, score)), 4)
        return RiskAssessment(
            intent_id=report.intent_id if report else "",
            score=score,
            mode=mode_for(score, self.thresholds),
            features=f,
        )


LearnedRisk = ModelRisk  # ancien nom


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=["train", "evaluate"])
    parser.add_argument("--algo", default="logreg", choices=["logreg", "gboost"])
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.cmd == "train":
        print(f"modèle enregistré : {save(train(args.algo, args.seed))}")
        return
    model = load() if ARTIFACT.exists() else train(args.algo, args.seed)
    res = evaluate(model)
    out = ROOT / "eval" / "results" / "risque.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

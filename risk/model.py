"""Prédicteur de risque appris : régression logistique ou gradient boosting, calibré.

Entraînement sur les mutations des intentions de RÉGLAGE uniquement ;
évaluation (AUROC, calibration) sur les mutations des intentions de TEST.

    python -m risk.model train --algo gboost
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

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, RiskAssessment, VerificationReport
from netctl.model import REPO_ROOT
from risk.features import compute, vector
from risk.gate import load_thresholds, mode_for

ARTIFACT = REPO_ROOT / "var" / "risk" / "risk_model.pkl"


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
    model = CalibratedClassifierCV(base, cv=3, method="sigmoid").fit(X, y)
    return model


def evaluate(model, rows: Optional[list[dict]] = None, seed: int = 7) -> dict:
    from risk.mutations import generate

    rows = rows if rows is not None else generate("test", per_intent=15, seed=seed)
    X, y = _xy(rows)
    p = model.predict_proba(X)[:, 1]
    frac_pos, mean_pred = calibration_curve(y, p, n_bins=5, strategy="quantile")
    return {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "auroc": round(float(roc_auc_score(y, p)), 4) if 0 < y.sum() < len(y) else None,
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


class LearnedRisk:
    """Implémente RiskModel ; entraîne le modèle à la volée s'il n'est pas encore sauvegardé."""

    def __init__(self, algo: str = "logreg", thresholds: dict[str, float] | None = None):
        self.thresholds = thresholds or load_thresholds()
        self.model = load() if ARTIFACT.exists() else train(algo)

    def assess(
        self,
        spec: IntentSpec,
        cand: ConfigCandidate,
        report: VerificationReport,
        snap: NetworkSnapshot,
        self_consistency: float = 1.0,
    ) -> RiskAssessment:
        f = compute(spec, cand, snap, report, self_consistency)
        score = float(self.model.predict_proba(np.array([vector(f)]))[0, 1])
        score = round(min(1.0, max(0.0, score)), 4)
        return RiskAssessment(
            intent_id=spec.intent_id, score=score, mode=mode_for(score, self.thresholds), features=f
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=["train", "evaluate"])
    parser.add_argument("--algo", default="logreg", choices=["logreg", "gboost"])
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.cmd == "train":
        model = train(args.algo, args.seed)
        print(f"modèle enregistré : {save(model)}")
    else:
        model = load() if ARTIFACT.exists() else train(args.algo, args.seed)
        res = evaluate(model)
        out = REPO_ROOT / "eval" / "results" / "risque.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

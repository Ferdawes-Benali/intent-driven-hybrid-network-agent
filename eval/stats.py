"""Statistiques d'une campagne : taux, violations, temps, intervalles de confiance à 95 %.

python -m eval.stats --name finale        # écrit summary.csv et summary.md
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from catalogue.loader import load_all
from contracts.io import read_jsonl
from contracts.models import RunRecord

RESULTS = Path(__file__).resolve().parent / "results"


def to_frame(path: Path) -> pd.DataFrame:
    expected = {e.id: e.expected for e in load_all()}
    rows = []
    for r in read_jsonl(path, RunRecord):
        status = r.translation.status if r.translation else "error"
        exp = expected.get(r.intent_id, "implement")
        deployed = r.deployment is not None and r.deployment.outcome == "deployed"
        rows.append(
            {
                "config": r.arm + ("+" + "+".join(r.ablations) if r.ablations else ""),
                "arm": r.arm,
                "intent_id": r.intent_id,
                "expected": exp,
                "seed": r.seed,
                "paraphrase": r.paraphrase,
                "status": status,
                "correct_change": float(exp == "implement" and deployed and r.checker_passed),
                "correct_decision": float(status == exp) if exp != "implement" else np.nan,
                "violation": float(r.invariant_violation_in_prod),
                "rolled_back": float(r.deployment is not None and r.deployment.outcome == "rolled_back"),
                "loss_pct": r.loss_pct,
                "rollback_ms": r.rollback_ms,
                "total_ms": r.total_ms,
                "tokens": r.translation.tokens if r.translation else 0,
                "attempts": r.translation.attempts if r.translation else 0,
                "human": r.human_validations,
            }
        )
    return pd.DataFrame(rows)


def bootstrap_ci(values: np.ndarray, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """IC à 95 % de la moyenne par bootstrap percentile (graine fixée)."""
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    means = rng.choice(values, size=(n, len(values)), replace=True).mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for config, g in df.groupby("config", sort=False):
        impl = g[g.expected == "implement"]
        other = g[g.expected != "implement"]
        lo, hi = bootstrap_ci(impl.correct_change.to_numpy())
        dlo, dhi = bootstrap_ci(other.correct_decision.to_numpy())
        out.append(
            {
                "config": config,
                "runs": len(g),
                "taux_corrects": impl.correct_change.mean() if len(impl) else np.nan,
                "ic95_bas": lo,
                "ic95_haut": hi,
                "violations_prod": int(g.violation.sum()),
                "decisions_correctes": other.correct_decision.mean() if len(other) else np.nan,
                "dec_ic95_bas": dlo,
                "dec_ic95_haut": dhi,
                "retours_arriere": int(g.rolled_back.sum()),
                "perte_moy_pct": g.loss_pct.mean(),
                "retour_arriere_ms_moy": g.rollback_ms.dropna().mean()
                if g.rollback_ms.notna().any()
                else np.nan,
                "temps_total_ms_moy": g.total_ms.mean(),
                "jetons_moy": g.tokens.mean(),
                "validations_humaines_moy": g.human.mean(),
            }
        )
    return pd.DataFrame(out)


def write(name: str) -> Path:
    folder = RESULTS / name
    df = to_frame(folder / "runs.jsonl")
    if df.empty:
        raise SystemExit(f"aucune exécution dans {folder / 'runs.jsonl'}")
    summary = summarize(df)
    summary.to_csv(folder / "summary.csv", index=False)
    (folder / "summary.md").write_text(summary.round(3).to_markdown(index=False), encoding="utf-8")
    return folder / "summary.csv"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    path = write(args.name)
    print(Path(path).with_suffix(".md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

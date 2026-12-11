"""Figures du rapport, régénérées par « make figures » à partir de summary.csv.

Une figure par mesure, une seule série par figure (pas de légende) : les
configurations sont nommées sur l'axe, les IC à 95 % en barres d'erreur.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from eval.stats import RESULTS, write  # noqa: E402

SERIES = "#257de0"  # teinte catégorielle n° 1 (une seule série par figure)
TEXT = "#333333"
GRID = "#e0e0e0"


def _style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.tick_params(colors=TEXT, labelsize=8)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def bar(
    df: pd.DataFrame, col: str, lo: str | None, hi: str | None, title: str, ylabel: str, out: Path, pct=False
):
    d = df.dropna(subset=[col])
    if d.empty:
        return None
    scale = 100 if pct else 1
    y = d[col] * scale
    fig, ax = plt.subplots(figsize=(max(5, 0.8 * len(d) + 2), 3.4), dpi=150)
    err = None
    if lo and hi:
        err = [
            ((d[col] - d[lo]).clip(lower=0) * scale).to_numpy(),
            ((d[hi] - d[col]).clip(lower=0) * scale).to_numpy(),
        ]
    ax.bar(
        range(len(d)),
        y,
        width=0.6,
        color=SERIES,
        yerr=err,
        capsize=3,
        error_kw={"elinewidth": 1, "ecolor": TEXT},
    )
    ax.set_xticks(range(len(d)), d["config"], rotation=30, ha="right")
    tops = y.to_numpy() + (err[1] if err is not None else 0)
    for i, (v, top) in enumerate(zip(y, tops, strict=False)):
        ax.annotate(
            f"{v:.0f}{'%' if pct else ''}",
            (i, top),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            fontsize=7,
            color=TEXT,
        )
    _style(ax, title, ylabel)
    if pct:
        ax.set_ylim(0, 112)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    return out


def make(name: str) -> list[Path]:
    folder = RESULTS / name
    write(name)
    df = pd.read_csv(folder / "summary.csv")
    figs = folder / "figures"
    figs.mkdir(exist_ok=True)
    made = [
        bar(
            df,
            "taux_corrects",
            "ic95_bas",
            "ic95_haut",
            "Changements corrects (intentions à réaliser)",
            "taux (%)",
            figs / "taux_corrects.png",
            pct=True,
        ),
        bar(
            df,
            "decisions_correctes",
            "dec_ic95_bas",
            "dec_ic95_haut",
            "Refus et clarifications corrects",
            "taux (%)",
            figs / "decisions.png",
            pct=True,
        ),
        bar(
            df,
            "violations_prod",
            None,
            None,
            "Violations d'invariant atteignant la production",
            "nombre",
            figs / "violations.png",
        ),
        bar(df, "temps_total_ms_moy", None, None, "Temps de bout en bout moyen", "ms", figs / "temps.png"),
    ]
    return [m for m in made if m]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    for path in make(args.name):
        print(path)


if __name__ == "__main__":
    main()

"""Métriques de l'analyse de cause racine (mêmes définitions que RCAEval).

- AC@k : part des cas où la vraie cause est dans les k premiers candidats.
- Avg@5 : moyenne de AC@1 ... AC@5.
Niveau « service » (le bon service) et niveau « indicateur » (bon service + bon indicateur,
avec la correspondance faute -> indicateur de RCAEval).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .data import to_service

RE1 = {"RE1-OB", "RE1-SS", "RE1-TT"}


def service_ranking(ranks: list[str]) -> list[str]:
    out: list[str] = []
    for r in ranks:
        s = to_service(r)
        if s not in out:
            out.append(s)
    return out


def fault_indicator(fault: str, dataset: str) -> str | None:
    if fault in ("cpu", "mem", "socket"):
        return fault
    if fault in ("delay", "loss"):
        return "latency"
    if fault == "disk":
        return "latency" if dataset in RE1 else "diskio"
    return None


def hit_positions(ranks: list[str], root: str, fault: str, dataset: str) -> tuple[int | None, int | None]:
    """Rang (1 = premier) du bon service et du bon indicateur ; None si absent."""
    s = service_ranking(ranks)
    pos_s = s.index(root) + 1 if root in s else None
    ind = fault_indicator(fault, dataset)
    pos_m = None
    if ind is not None:
        for i, r in enumerate(ranks):
            # RCAEval compare (service, indicateur) sans rattacher « -db »
            if "_" in r and r.split("_")[0] == root and r.split("_")[1] == ind:
                pos_m = i + 1
                break
    return pos_s, pos_m


def ac_at(pos: pd.Series, k: int) -> float:
    return float((pos.fillna(10**6) <= k).mean())


def avg_at(pos: pd.Series, k: int = 5) -> float:
    return float(np.mean([ac_at(pos, j) for j in range(1, k + 1)]))


def case_avg5(pos: pd.Series) -> pd.Series:
    """Contribution de chaque cas à Avg@5 (pour les tests appariés et le bootstrap)."""
    p = pos.fillna(10**6)
    return sum((p <= j).astype(float) for j in range(1, 6)) / 5


def summarize(res: pd.DataFrame, by: list[str] | None = None, col: str = "pos_service") -> pd.DataFrame:
    def _f(g):
        return pd.Series({
            "n": len(g),
            "AC@1": ac_at(g[col], 1),
            "AC@3": ac_at(g[col], 3),
            "Avg@5": avg_at(g[col], 5),
        })
    if by:
        return res.groupby(by).apply(_f, include_groups=False).reset_index()
    return _f(res).to_frame().T


def bootstrap_ci(values: np.ndarray, n_boot: int = 2000, seed: int = 0, alpha: float = 0.05) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    values = np.asarray(values, dtype=float)
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    means = values[idx].mean(axis=1)
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))


def paired_comparison(a: pd.Series, b: pd.Series, n_boot: int = 2000, seed: int = 0) -> dict:
    """Compare deux méthodes sur les mêmes cas : McNemar exact sur AC@1, bootstrap apparié sur Avg@5."""
    a1 = (a.fillna(10**6) <= 1).to_numpy()
    b1 = (b.fillna(10**6) <= 1).to_numpy()
    n01 = int((~a1 & b1).sum())
    n10 = int((a1 & ~b1).sum())
    p_mcnemar = float(stats.binomtest(min(n01, n10), n01 + n10, 0.5).pvalue) if n01 + n10 > 0 else 1.0
    d = (case_avg5(b) - case_avg5(a)).to_numpy()
    lo, hi = bootstrap_ci(d, n_boot=n_boot, seed=seed)
    return {
        "delta_AC@1": float(b1.mean() - a1.mean()),
        "b_only_correct": n01,
        "a_only_correct": n10,
        "p_mcnemar": p_mcnemar,
        "delta_Avg@5": float(d.mean()),
        "delta_Avg@5_ci_low": lo,
        "delta_Avg@5_ci_high": hi,
    }

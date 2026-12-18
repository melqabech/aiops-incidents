"""Type de panne : CPU, mémoire, disque, latence, perte réseau, sockets ou faute de code.

À partir de la signature du service suspect (quels indicateurs ont bougé, dans quel sens,
à quel moment), un classifieur LightGBM prédit la nature de la panne. C'est ce qui permet
ensuite de choisir la bonne procédure (runbook) dans la base de connaissances.
"""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd

from .config import METRIC_TYPES, SEED

CLASSES = ["cpu", "mem", "disk", "delay", "loss", "socket", "code"]


def fault_class(fault: str) -> str:
    return "code" if fault.startswith("f") else fault


def type_features(sf: pd.DataFrame) -> list[str]:
    cols = []
    for t in METRIC_TYPES:
        cols += [f"{t}_z_max", f"{t}_z_min", f"{t}_z_q90", f"{t}_onset"]
    cols += ["z_max", "z_absmax", "z_med", "z_q90", "frac_anom", "ks", "onset", "n_anom", "rel_z_med", "rel_z_max"]
    return [c for c in cols if c in sf.columns]


def add_relative_type_features(rows: pd.DataFrame) -> pd.DataFrame:
    """Part de chaque type d'indicateur dans la déviation du service (comparable entre systèmes)."""
    rows = rows.copy()
    q = rows[[f"{t}_z_q90" for t in METRIC_TYPES if f"{t}_z_q90" in rows]].clip(lower=0).fillna(0)
    tot = q.sum(axis=1).replace(0, np.nan)
    for c in q.columns:
        rows[f"share_{c}"] = (q[c] / tot).fillna(0)
    return rows


def fit_classifier(X: pd.DataFrame, y: pd.Series, seed: int = SEED) -> lgb.LGBMClassifier:
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=10,
                           subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                           class_weight="balanced", random_state=seed, verbose=-1, n_jobs=1)
    m.fit(X, y)
    return m

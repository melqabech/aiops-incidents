"""Localisation de la cause racine : classement appris des services suspects.

Idée : les méthodes de référence classent les indicateurs avec une seule statistique
(BARO : le z-score robuste maximal). On décrit plutôt chaque service par la *forme* de sa
déviation (ampleur, persistance, moment d'apparition, type d'indicateur touché) et on
apprend à classer les services avec LightGBM LambdaRank (apprentissage de classement,
un groupe = un incident). L'évaluation se fait sur un système jamais vu à l'entraînement.
"""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd

from .config import SEED
from .features import FEATURE_EXCLUDE

# Variables qui décrivent le service plutôt que l'incident : exclues pour ne pas apprendre
# « quels services le benchmark a choisi de casser » au lieu du signal de panne.
STATIC = ["n_metrics", "pre_noise", "n_services"]

RANKER_PARAMS = dict(
    n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=20,
    subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1, n_jobs=1,
)


def feature_columns(sf: pd.DataFrame) -> list[str]:
    return [c for c in sf.columns if c not in FEATURE_EXCLUDE and c not in STATIC]


def fit_ranker(sf: pd.DataFrame, feats: list[str], seed: int = SEED) -> lgb.LGBMRanker:
    sf = sf.sort_values(["case", "service"])
    groups = sf.groupby("case", sort=False).size().to_numpy()
    model = lgb.LGBMRanker(random_state=seed, **RANKER_PARAMS)
    model.fit(sf[feats], sf["label"], group=groups)
    return model


def grouped_predict(sf: pd.DataFrame, group_col: str, seed: int = SEED) -> pd.Series:
    """Prédiction « hors groupe » : chaque groupe (ex. système) est prédit par un modèle
    entraîné sur les autres groupes."""
    feats = feature_columns(sf)
    pred = pd.Series(np.nan, index=sf.index)
    for g in sf[group_col].unique():
        tr, te = sf[sf[group_col] != g], sf[sf[group_col] == g]
        pred.loc[te.index] = fit_ranker(tr, feats, seed).predict(te[feats])
    return pred


def positions(sf: pd.DataFrame, score: np.ndarray | pd.Series, ascending: bool = False) -> pd.Series:
    """Rang du vrai service racine dans le classement de chaque cas (1 = premier)."""
    d = sf[["case", "service", "label"]].copy()
    d["s"] = np.asarray(score, dtype=float)
    d = d.sort_values(["case", "s", "service"], ascending=[True, ascending, True])
    d["r"] = d.groupby("case").cumcount() + 1
    return d[d["label"] == 1].set_index("case")["r"]


def ranked_services(sf_case: pd.DataFrame, score) -> list[str]:
    d = sf_case.assign(s=np.asarray(score, dtype=float)).sort_values(["s", "service"], ascending=[False, True])
    return d["service"].tolist()


def metric_ranking(mf_case: pd.DataFrame, services: list[str]) -> list[str]:
    """Classement fin : services dans l'ordre prédit, puis leurs indicateurs par déviation persistante."""
    out = []
    for s in services:
        sub = mf_case[mf_case["service"] == s].sort_values(["z_q90", "z_absmax"], ascending=False)
        out += sub["metric"].tolist()
    return out

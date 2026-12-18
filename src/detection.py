"""Détection en ligne du début d'un incident, sans connaître l'instant d'injection.

À chaque seconde t, chaque indicateur est comparé à sa propre référence glissante
(médiane et écart interquartile des REF secondes qui précèdent, décalées de GAP secondes
pour ne pas absorber le début de la panne). Le score de l'instant est la moyenne des
3 indicateurs les plus déviants, lissée sur SMOOTH secondes. Une alerte est levée quand le
score dépasse un seuil calibré sur d'autres systèmes (taux de fausses alertes cible).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import drop_constant

REF = 120
GAP = 10
SMOOTH = 10
TOPK = 3
Z_CAP = 1000.0


def zmatrix(df: pd.DataFrame) -> tuple[np.ndarray, list[str], np.ndarray]:
    """|z| robuste glissant et lissé de chaque indicateur (lignes = secondes).

    L'échelle de chaque indicateur a un plancher tiré des REF premières secondes du cas
    (écart interquartile, demi-écart-type, 10 % de l'étendue) : sans lui, un indicateur
    presque constant (compteur d'erreurs à 0) produit des z-scores démesurés au moindre
    à-coup. Les z-scores sont plafonnés à Z_CAP.
    """
    df = drop_constant(df)
    x = df.drop(columns=["time"]).astype(float)
    ref = x.shift(GAP)
    roll = ref.rolling(REF, min_periods=REF)
    med = roll.median()
    iqr = roll.quantile(0.75) - roll.quantile(0.25)
    init = x.iloc[:REF]
    floor = np.maximum.reduce([
        (init.quantile(0.75) - init.quantile(0.25)).to_numpy(),
        0.5 * init.std().to_numpy(),
        0.1 * (init.max() - init.min()).to_numpy(),
    ])
    scale = np.maximum.reduce([
        iqr.to_numpy(), np.broadcast_to(floor, x.shape),
        0.05 * np.abs(med.to_numpy()), np.full(x.shape, 1e-3),
    ])
    z = np.minimum(np.abs((x.to_numpy() - med.to_numpy()) / scale), Z_CAP)
    z = pd.DataFrame(z).rolling(SMOOTH, min_periods=SMOOTH).median().to_numpy()
    return df["time"].to_numpy(), list(x.columns), z


def normal_noise(df: pd.DataFrame, t0: int, q: float = 0.99) -> pd.Series:
    """Bruit « normal » de chaque indicateur : quantile q de |z| avant l'incident."""
    t, cols, z = zmatrix(df)
    pre = (t < t0) & ~np.isnan(z).all(axis=1)
    if pre.sum() < 10:
        return pd.Series(dtype=float)
    return pd.Series(np.nanquantile(z[pre], q, axis=0), index=cols)


def anomaly_score(df: pd.DataFrame, noise: pd.Series | None = None) -> pd.DataFrame:
    """Score d'anomalie par seconde (colonnes time, score, top_metric).

    `noise` : bruit normal de chaque indicateur appris sur l'historique du même système
    (autres incidents, périodes avant panne). Chaque |z| est divisé par ce bruit, ce qui
    neutralise les indicateurs naturellement agités. Le score est la moyenne des TOPK
    indicateurs les plus déviants.
    """
    t, cols, z = zmatrix(df)
    valid = ~np.isnan(z).all(axis=1)
    zz = np.nan_to_num(z, nan=0.0)
    if noise is not None and len(noise):
        n = noise.reindex(cols).fillna(noise.median() if len(noise) else 1.0).clip(lower=1.0).to_numpy()
        zz = zz / n
    top = np.sort(zz, axis=1)[:, -TOPK:].mean(axis=1)
    out = pd.DataFrame({"time": t, "score": np.log1p(top), "top_metric": np.array(cols)[zz.argmax(axis=1)]})
    out.loc[~valid, "score"] = np.nan
    return out


def calibrate_threshold(pre_max: np.ndarray, target_fa: float = 0.1) -> float:
    """Seuil tel qu'une part `target_fa` des périodes normales de référence déclenche une alerte."""
    return float(np.quantile(np.nan_to_num(pre_max, nan=0.0), 1 - target_fa))


def first_alarm(score: pd.DataFrame, threshold: float, start: int | None = None) -> int | None:
    s = score if start is None else score[score["time"] >= start]
    hit = s[s["score"] > threshold]
    return int(hit["time"].iloc[0]) if len(hit) else None


def evaluate_detection(score: pd.DataFrame, t0: int, threshold: float, horizon: int = 300) -> dict:
    """Fausse alerte avant t0 ? Détection dans les `horizon` secondes après t0 ? Délai ?"""
    pre = score[(score["time"] < t0) & score["score"].notna()]
    fa = bool((pre["score"] > threshold).any())
    post = score[(score["time"] >= t0) & (score["time"] < t0 + horizon)]
    hit = post[post["score"] > threshold]
    det = int(hit["time"].iloc[0]) if len(hit) else None
    return {
        "false_alarm": fa,
        "pre_seconds": int(len(pre)),
        "detected": det is not None,
        "delay_s": (det - t0) if det is not None else np.nan,
        "t_detect": det,
    }

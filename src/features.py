"""Signature statistique d'un incident : comment chaque indicateur a changé après l'instant t0.

Pour chaque indicateur on mesure l'ampleur du changement (z-scores robustes, KS), sa
persistance et son **moment d'apparition** (onset). Le moment d'apparition porte une idée
causale simple : une cause précède ses effets, donc le service fautif dévie en général
avant les services qui l'appellent.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .config import METRIC_TYPES
from .data import drop_constant, indicator, to_service

Z_ON = 3.0      # seuil |z| pour déclarer un point anormal
SUSTAIN = 3     # nombre de secondes consécutives pour dater l'apparition


def robust_z(normal: np.ndarray, anomal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    med = np.median(normal)
    q1, q3 = np.percentile(normal, [25, 75])
    iqr = q3 - q1
    if iqr <= 0:
        iqr = np.std(normal) * 1.349
    if iqr <= 0:
        iqr = max(abs(med) * 0.01, 1e-6)
    return (normal - med) / iqr, (anomal - med) / iqr


def onset_seconds(z: np.ndarray, thr: float = Z_ON, sustain: int = SUSTAIN) -> float:
    """Première seconde (après t0) où |z| dépasse le seuil pendant `sustain` points de suite."""
    above = np.abs(z) > thr
    if sustain > 1 and len(above) >= sustain:
        run = np.convolve(above.astype(int), np.ones(sustain, dtype=int), mode="valid") == sustain
    else:
        run = above
    hit = np.flatnonzero(run)
    return float(hit[0]) if len(hit) else float(len(z))


def metric_features(win: pd.DataFrame, t0: int) -> pd.DataFrame:
    """Une ligne par indicateur non constant de la fenêtre."""
    df = drop_constant(win)
    normal = df[df["time"] < t0]
    anomal = df[df["time"] >= t0]
    n_after = max(len(anomal), 1)
    rows = []
    for col in df.columns:
        if col == "time":
            continue
        a = normal[col].to_numpy(dtype=float)
        b = anomal[col].to_numpy(dtype=float)
        if len(a) < 10 or len(b) < 10:
            continue
        za, zb = robust_z(a, b)
        sd = a.std() if a.std() > 0 else 1e-6
        rows.append({
            "metric": col,
            "service": to_service(col),
            "mtype": indicator(col),
            "z_max": float(zb.max()),                    # = score de BARO
            "z_min": float(zb.min()),
            "z_absmax": float(np.abs(zb).max()),
            "z_med": float(np.median(zb)),
            "z_q90": float(np.quantile(np.abs(zb), 0.9)),
            "frac_anom": float((np.abs(zb) > Z_ON).mean()),
            "pre_noise": float((np.abs(za) > Z_ON).mean()),
            "shift_sd": float((b.mean() - a.mean()) / sd),
            "ks": float(stats.ks_2samp(a, b).statistic),
            "onset": onset_seconds(zb) / n_after,
        })
    return pd.DataFrame(rows)


def service_features(mf: pd.DataFrame) -> pd.DataFrame:
    """Agrège les indicateurs par service et ajoute des variables relatives au cas.

    Les variables relatives (rapport au maximum du cas, écart à l'apparition la plus
    précoce) rendent la signature comparable d'un système à l'autre.
    """
    if mf.empty:
        return pd.DataFrame()
    g = mf.groupby("service")
    out = pd.DataFrame({
        "z_max": g["z_max"].max(),
        "z_absmax": g["z_absmax"].max(),
        "z_med": g["z_med"].max(),
        "z_q90": g["z_q90"].max(),
        "frac_anom": g["frac_anom"].max(),
        "ks": g["ks"].max(),
        "onset": g.apply(lambda x: x.loc[x["frac_anom"] > 0.05, "onset"].min()
                         if (x["frac_anom"] > 0.05).any() else 1.0, include_groups=False),
        "n_metrics": g.size(),
        "n_anom": g.apply(lambda x: int((x["z_q90"] > Z_ON).sum()), include_groups=False),
        "pre_noise": g["pre_noise"].mean(),
    })
    for t in METRIC_TYPES:
        sub = mf[mf["mtype"] == t].groupby("service")
        out[f"{t}_z_max"] = sub["z_max"].max()
        out[f"{t}_z_min"] = sub["z_min"].min()
        out[f"{t}_z_q90"] = sub["z_q90"].max()
        out[f"{t}_onset"] = sub["onset"].min()
    out = out.reset_index()
    # variables relatives au cas
    for c in ["z_max", "z_absmax", "z_med", "z_q90", "ks", "frac_anom"]:
        m = out[c].max()
        out[f"rel_{c}"] = out[c] / m if m > 0 else 0.0
        out[f"rank_{c}"] = out[c].rank(ascending=False, method="min")
    out["onset_gap"] = out["onset"] - out["onset"].min()
    out["rank_onset"] = out["onset"].rank(ascending=True, method="min")
    out["n_services"] = len(out)
    return out


FEATURE_EXCLUDE = {"case", "service", "label", "dataset", "system", "suite", "fault", "root", "ranker_score", "delta"}

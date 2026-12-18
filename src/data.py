"""Chargement des cas RCAEval (copie Parquet) avec le prétraitement du protocole officiel.

Le prétraitement reproduit celui de `main.py` de RCAEval : suppression de la latence p50,
latence p90 renommée `_latency`, infinis -> NaN, report de la dernière valeur, NaN -> 0,
puis fenêtre de 10 minutes de part et d'autre de l'instant d'injection.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .config import RAW_DIR, WINDOW_S


def case_index(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    """Index des 735 cas (cause racine, type de faute, instant d'injection...)."""
    idx = pd.read_parquet(raw_dir / "cases.parquet")
    idx["system"] = idx["dataset"].str[-2:].str.lower()
    idx["suite"] = idx["dataset"].str[:3]
    present = {p.name for p in raw_dir.iterdir() if p.is_dir()}
    return idx[idx["case"].isin(present)].reset_index(drop=True)


def read_inject_time(case: str, raw_dir: Path = RAW_DIR) -> int:
    return int((raw_dir / case / "inject_time.txt").read_text().strip().splitlines()[0])


def clean_metrics(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "time.1" in df:
        df = df.drop(columns=["time.1"])
    df = df.loc[:, ~df.columns.str.endswith("_latency-50")]
    df = df.rename(columns={c: c.replace("_latency-90", "_latency") for c in df.columns})
    df = df.replace([np.inf, -np.inf], np.nan).ffill().fillna(0)
    df["time"] = df["time"].astype("int64")
    return df.sort_values("time").reset_index(drop=True)


def read_metrics(case: str, raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    """Toutes les métriques du cas, nettoyées (sans fenêtre)."""
    return clean_metrics(pd.read_parquet(raw_dir / case / "metrics.parquet"))


def window(df: pd.DataFrame, t0: int, window_s: int = WINDOW_S) -> pd.DataFrame:
    normal = df[df["time"] < t0].tail(window_s)
    anomal = df[df["time"] >= t0].head(window_s)
    return pd.concat([normal, anomal], ignore_index=True)


def drop_constant(df: pd.DataFrame) -> pd.DataFrame:
    keep = [c for c in df.columns if c == "time" or (df[c] != df[c].iloc[0]).any()]
    return df[keep]


def read_logs(case: str, raw_dir: Path = RAW_DIR) -> pd.DataFrame | None:
    p = raw_dir / case / "logs.parquet"
    if not p.exists():
        return None
    logs = pd.read_parquet(p)
    logs["timestamp"] = pd.to_numeric(logs["timestamp"], errors="coerce")
    # certains fichiers donnent le temps en nanosecondes
    if logs["timestamp"].median() > 1e12:
        logs["timestamp"] = logs["timestamp"] // 1_000_000_000
    logs["message"] = logs["message"].fillna("").astype(object).map(str)
    logs["container_name"] = logs["container_name"].fillna("").astype(object).map(str)
    return logs.dropna(subset=["timestamp"])


def to_service(name: str) -> str:
    """Service d'une colonne « <service>_<indicateur> » (une base « -db » est rattachée à son service)."""
    return name.split("_")[0].replace("-db", "")


def indicator(name: str) -> str:
    return name.split("_", 1)[1] if "_" in name else "unknown"


@dataclass
class Case:
    case: str
    dataset: str
    suite: str
    system: str
    root_cause_service: str
    fault: str
    inject_time: int


def iter_cases(idx: pd.DataFrame):
    for r in idx.itertuples(index=False):
        yield Case(r.case, r.dataset, r.suite, r.system, r.root_cause_service, r.fault, int(r.inject_time))

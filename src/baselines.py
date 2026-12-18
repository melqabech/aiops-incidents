"""Méthodes de référence de RCAEval, lancées sur nos fenêtres (même protocole que main.py).

Chaque appel renvoie le classement des indicateurs « <service>_<indicateur> » du plus au
moins suspect. Les résultats sont mis en cache dans data/processed/ranks/<méthode>.jsonl.
"""
from __future__ import annotations

import json
import zlib
import os
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from .config import PROCESSED_DIR
from .data import read_metrics, window

RANK_DIR = PROCESSED_DIR / "ranks"
RANK_DIR.mkdir(parents=True, exist_ok=True)

# méthode -> suites/systèmes où elle tient en temps raisonnable sur 4 CPU
BASELINES = {
    "baro": None,              # BARO (FSE 2024) : z-score robuste, max après l'injection
    "nsigma": None,            # z-score classique (moyenne / écart-type)
    "e_diagnosis": None,       # ε-Diagnosis : test à deux échantillons
    "circa": {"ob", "ss"},     # CIRCA (KDD 2022) : graphe causal + régression (≈ 70 s par cas sur Train Ticket)
    "pc_pagerank": {"ob", "ss"},       # graphe causal PC + PageRank
    "granger_pagerank": {"ob", "ss"},  # graphe de Granger + PageRank
    "dummy": None,             # ordre aléatoire (plancher du hasard)
}


def _run_one(method: str, case: str, dataset: str, t0: int) -> dict:
    warnings.filterwarnings("ignore")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    import RCAEval.e2e as e2e

    df = window(read_metrics(case), t0)
    st = time.time()
    try:
        if method == "dummy":
            cols = [c for c in df.columns if c != "time"]
            rng = np.random.default_rng(zlib.crc32(case.encode()))
            ranks = list(rng.permutation(cols))
        else:
            out = getattr(e2e, method)(
                df.copy(), t0, dataset=dataset.lower(), anomalies=None, dk_select_useful=False,
                sli=None, verbose=False, n_iter=df.shape[1] - 1,
            )
            ranks = [str(r) for r in out["ranks"]]
        err = None
    except Exception as ex:  # une méthode qui échoue sur un cas est comptée comme un échec
        ranks, err = [], repr(ex)[:200]
    return {"case": case, "method": method, "ranks": ranks, "seconds": time.time() - st, "error": err}


def load_ranks(method: str) -> dict[str, dict]:
    p = RANK_DIR / f"{method}.jsonl"
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text().splitlines():
        r = json.loads(line)
        out[r["case"]] = r
    return out


def run_baseline(method: str, idx, workers: int = 4) -> dict[str, dict]:
    done = load_ranks(method)
    allowed = BASELINES.get(method)
    todo = [r for r in idx.itertuples(index=False)
            if r.case not in done and (allowed is None or r.system in allowed)]
    p = RANK_DIR / f"{method}.jsonl"
    with ProcessPoolExecutor(max_workers=workers) as ex, open(p, "a") as f:
        futs = [ex.submit(_run_one, method, r.case, r.dataset, int(r.inject_time)) for r in todo]
        for fu in as_completed(futs):
            res = fu.result()
            f.write(json.dumps(res) + "\n")
            f.flush()
    return load_ranks(method)

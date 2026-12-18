"""Journaux applicatifs : modèles de messages (templates) et preuves pour l'agent.

Un message est réduit à son modèle en masquant ce qui varie (nombres, identifiants,
adresses, horodatages). On compare ensuite, pour chaque service, les modèles avant et
après le début de l'incident : modèles nouveaux, modèles d'erreur en hausse.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .data import to_service

_MASKS = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"), "<TS>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<UUID>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"), "<IP>"),
    (re.compile(r"\b[0-9a-f]{12,}\b", re.I), "<HEX>"),
    (re.compile(r"\[[^\]]*,[0-9a-f]{8,}[^\]]*\]", re.I), "[<TRACE>]"),
    (re.compile(r"(?<![A-Za-z])-?\d+(?:\.\d+)?"), "<N>"),
    (re.compile(r"\s+"), " "),
]
ERROR_RE = re.compile(
    r"error|exception|fail|refused|timeout|timed out|unavailable|denied|not supported|"
    r"shutting down|shut down|panic|fatal|\b5\d\d\b|<N> <N>\.<N> ms|status code|traceback|caused by",
    re.I,
)


def template(msg: str) -> str:
    t = str(msg)[:400] if isinstance(msg, str) else ""
    for rx, rep in _MASKS:
        t = rx.sub(rep, t)
    return t.strip()


def is_error(tpl: str, raw: str = "") -> bool:
    if re.search(r"\b5\d\d\b", raw[:200]) and ("POST" in raw or "GET" in raw):
        return True
    return bool(ERROR_RE.search(tpl)) and "successful" not in tpl.lower()


def log_evidence(logs: pd.DataFrame, t0: int, window_s: int = 600, max_per_service: int = 3) -> pd.DataFrame:
    """Par service : volume avant/après, modèles nouveaux, modèles d'erreur, exemples."""
    lg = logs[(logs["timestamp"] >= t0 - window_s) & (logs["timestamp"] < t0 + window_s)].copy()
    if lg.empty:
        return pd.DataFrame()
    lg["service"] = lg["container_name"].map(lambda s: to_service(s.replace("_", "-")))
    lg["after"] = lg["timestamp"] >= t0
    lg["tpl"] = lg["message"].map(template)
    lg["err"] = [is_error(t, m) for t, m in zip(lg["tpl"], lg["message"])]
    rows = []
    for svc, g in lg.groupby("service"):
        before, after = g[~g["after"]], g[g["after"]]
        tb, ta = set(before["tpl"]), after["tpl"].value_counts()
        new = [t for t in ta.index if t not in tb]
        err_b, err_a = int(before["err"].sum()), int(after["err"].sum())
        err_tpls = after[after["err"]]["tpl"].value_counts()
        examples = []
        for t in list(err_tpls.index[:max_per_service]) + new[:max_per_service]:
            if t not in examples:
                examples.append(t)
        rows.append({
            "service": svc,
            "n_before": len(before), "n_after": len(after),
            "volume_ratio": (len(after) + 1) / (len(before) + 1),
            "err_before": err_b, "err_after": err_a,
            "err_ratio": (err_a + 1) / (err_b + 1),
            "n_new_templates": len(new),
            "n_new_error_templates": int(sum(1 for t in new if ERROR_RE.search(t))),
            "examples": examples[: 2 * max_per_service],
        })
    out = pd.DataFrame(rows)
    out["log_score"] = np.log(out["err_ratio"]) + 0.5 * np.log1p(out["n_new_error_templates"])
    return out.sort_values("log_score", ascending=False).reset_index(drop=True)

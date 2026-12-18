"""Couche de service partagée par l'API et le tableau de bord : analyser un incident."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from . import config as C
from . import data as D
from .agent import IncidentAgent
from .features import metric_features, service_features


@lru_cache(maxsize=1)
def models() -> dict:
    return joblib.load(C.MODELS_DIR / "aiops_models.joblib")


@lru_cache(maxsize=1)
def index():
    from .kb import Embedder, Index, incident_doc, load_markdown_docs
    hist_path = C.PROCESSED_DIR / "incident_history.parquet"
    docs = load_markdown_docs()
    if hist_path.exists():
        h = pd.read_parquet(hist_path)
        docs += [incident_doc(r.case, r.system, r.service, r.fault, r.evidence) for r in h.itertuples(index=False)]
    return Index(docs, Embedder(cache_dir=str(C.MODELS_DIR / "embeddings")))


@lru_cache(maxsize=1)
def llm():
    path = os.environ.get("AIOPS_GGUF", str(C.MODELS_DIR / "llm" / "qwen2.5-3b-instruct-q4_k_m.gguf"))
    if os.environ.get("OLLAMA_MODEL"):
        from .llm import OllamaLLM
        return OllamaLLM(os.environ["OLLAMA_MODEL"], os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    if os.environ.get("GEMINI_API_KEY"):
        from .llm import GeminiLLM
        return GeminiLLM()
    if Path(path).exists():
        from .llm import LlamaCppLLM
        return LlamaCppLLM(path)
    return None


def signature(metrics: pd.DataFrame, t0: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    win = D.window(D.clean_metrics(metrics), t0)
    mf = metric_features(win, t0)
    return mf, service_features(mf)


def analyze(metrics: pd.DataFrame, t0: int, system: str, logs: pd.DataFrame | None = None,
            case: str = "incident", use_llm: bool = False) -> dict:
    mf, sf = signature(metrics, t0)
    # l'historique exclut l'incident analysé lui-même et ses répétitions
    grp = case.rsplit("_", 1)[0]
    agent = IncidentAgent(models(), index(), llm() if use_llm else None,
                          history_filter=lambda st, d: d.meta.get("system") != st["system"]
                          or d.meta.get("case", "").rsplit("_", 1)[0] == grp)
    st = agent.run(case, system, t0, sf, mf, logs)
    return {k: st.get(k) for k in ["candidates", "fault_proba", "log_evidence", "retrieved", "diagnosis",
                                   "guardrail", "report", "timings", "llm_raw"]}


def analyze_case(case: str, use_llm: bool = False) -> dict:
    idx = D.case_index().set_index("case")
    r = idx.loc[case]
    out = analyze(pd.read_parquet(C.RAW_DIR / case / "metrics.parquet"), int(r.inject_time), r.system,
                  D.read_logs(case), case=case, use_llm=use_llm)
    out["truth"] = {"service": r.root_cause_service, "fault": r.fault}
    return out

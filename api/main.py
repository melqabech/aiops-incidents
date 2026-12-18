"""API d'analyse d'incident.

    uvicorn api.main:app --reload
    POST /analyze        {"case": "re2ob_checkoutservice_mem_1", "use_llm": false}
    POST /analyze/raw    {"system": "ob", "t0": 1705353846, "metrics": [{"time": ..., "<service>_<indicateur>": ...}, ...]}
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src import data as D
from src import service as S

app = FastAPI(title="AIOps : analyse d'incidents", version="1.0")


class CaseRequest(BaseModel):
    case: str = Field(examples=["re2ob_checkoutservice_mem_1"])
    use_llm: bool = False


class RawRequest(BaseModel):
    system: str = Field(examples=["ob"])
    t0: int
    metrics: list[dict]
    use_llm: bool = False


def _clean(out: dict) -> dict:
    out = dict(out)
    out["retrieved"] = [{k: v for k, v in r.items() if k != "texte"} for r in out.get("retrieved") or []]
    return out


@app.get("/health")
def health():
    return {"status": "ok", "models": sorted(S.models().keys())}


@app.get("/cases")
def cases(system: str | None = None, suite: str | None = None, limit: int = 50):
    idx = D.case_index()
    if system:
        idx = idx[idx.system == system]
    if suite:
        idx = idx[idx.suite == suite.upper()]
    return idx[["case", "dataset", "root_cause_service", "fault"]].head(limit).to_dict(orient="records")


@app.post("/analyze")
def analyze(req: CaseRequest):
    if req.case not in set(D.case_index().case):
        raise HTTPException(404, f"cas inconnu : {req.case}")
    return _clean(S.analyze_case(req.case, use_llm=req.use_llm))


@app.post("/analyze/raw")
def analyze_raw(req: RawRequest):
    df = pd.DataFrame(req.metrics)
    if "time" not in df:
        raise HTTPException(422, "la colonne « time » (secondes Unix) est obligatoire")
    return _clean(S.analyze(df, req.t0, req.system, use_llm=req.use_llm))

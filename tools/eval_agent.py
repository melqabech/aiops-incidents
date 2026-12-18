"""Évaluation de l'agent (RAG + LLM local) sur des incidents d'un système jamais vu.

Usage :
    python tools/eval_agent.py --retrieval            # recherche documentaire seule, 735 cas, sans LLM
    python tools/eval_agent.py --llm models/llm/qwen2.5-3b-instruct-q4_k_m.gguf --n 120
Le modèle statistique (classement, type de panne) utilisé pour un incident est entraîné
sans le système de cet incident ; l'historique d'incidents ne contient que des incidents
du même système, hors pannes identiques (même service et même type) : on ne retrouve donc
jamais « la réponse » dans l'historique.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src import config as C
from src import data as D
from src import fault_type as FT
from src import rca as R
from src.agent import IncidentAgent, incident_evidence_text
from src.kb import Embedder, Index, incident_doc, load_markdown_docs
from src.logs import log_evidence

HIST_PATH = C.PROCESSED_DIR / "incident_history.parquet"
OUT_DIR = C.REPORTS_DIR / "agent"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _hist_one(args):
    warnings.filterwarnings("ignore")
    case, system, root, fault, t0, mf_case = args
    lg = D.read_logs(case)
    ev = log_evidence(lg, t0) if lg is not None else None
    return {"case": case, "system": system, "service": root, "fault": fault,
            "evidence": incident_evidence_text(root, mf_case, ev)}


def build_history(idx, mf):
    if HIST_PATH.exists():
        return pd.read_parquet(HIST_PATH)
    jobs = [(r.case, r.system, r.root_cause_service, r.fault, int(r.inject_time), mf[mf.case == r.case])
            for r in idx.itertuples(index=False)]
    with ProcessPoolExecutor(3) as ex:
        rows = list(ex.map(_hist_one, jobs, chunksize=4))
    h = pd.DataFrame(rows)
    h.to_parquet(HIST_PATH, index=False)
    return h


def group_of(case: str) -> str:
    return case.rsplit("_", 1)[0]


def service_fault(case: str) -> tuple[str, str]:
    parts = case.split("_")
    return parts[1], parts[2]


def strict_filter(st, doc) -> bool:
    """Exclut : autre système, et toute panne identique (même service et même type de panne,
    quelle que soit la suite) : l'historique ne contient jamais « la réponse »."""
    if doc.meta.get("system") != st["system"]:
        return True
    return (doc.meta.get("service"), doc.meta.get("fault")) == service_fault(st["case"])


def loso_models(sf: pd.DataFrame) -> dict:
    feats = R.feature_columns(sf)
    rows = FT.add_relative_type_features(sf[sf.label == 1].copy())
    rows["y"] = rows.fault.map(FT.fault_class)
    tfeats = FT.type_features(rows) + [c for c in rows.columns if c.startswith("share_")]
    out = {}
    for s in ["ob", "ss", "tt"]:
        out[s] = {"ranker": R.fit_ranker(sf[sf.system != s], feats), "ranker_features": feats,
                  "classifier": FT.fit_classifier(rows[rows.system != s][tfeats], rows[rows.system != s].y),
                  "classifier_features": tfeats}
    return out


def make_index(hist: pd.DataFrame) -> Index:
    docs = load_markdown_docs() + [incident_doc(r.case, r.system, r.service, r.fault, r.evidence)
                                   for r in hist.itertuples(index=False)]
    emb = Embedder(cache_dir=str(C.MODELS_DIR / "embeddings"))
    print("embeddings :", emb.backend, flush=True)
    return Index(docs, emb)


def retrieval_eval(idx, sf, mf, hist, index, models):
    """Pour chaque incident : le runbook trouvé correspond-il au vrai type de panne ?
    Les incidents passés retrouvés ont-ils le même type de panne ?
    Trois requêtes comparées : preuves brutes (abréviations des indicateurs), preuves en
    français, preuves + type de panne prédit par le classifieur (recherche hybride)."""
    from src.agent import MTYPE_FR, TYPE_FR, describe_service
    rb_class = {"RB-CPU": "cpu", "RB-MEM": "mem", "RB-DISK": "disk", "RB-NET-DELAY": "delay",
                "RB-NET-LOSS": "loss", "RB-SOCKET": "socket", "RB-CODE": "code"}
    family = {"cpu": "res", "disk": "res", "delay": "net", "loss": "net", "mem": "mem", "socket": "sock", "code": "code"}
    hist_i = hist.set_index("case")
    rows = []
    for r in idx.itertuples(index=False):
        y = FT.fault_class(r.fault)
        sfc = sf[sf.case == r.case]
        mfc = mf[mf.case == r.case]
        m = models[r.system]
        top = sfc.assign(s=m["ranker"].predict(sfc[m["ranker_features"]])).sort_values("s", ascending=False).iloc[0]["service"]
        fr = describe_service(top, mfc)
        raw = fr
        for k, v in MTYPE_FR.items():
            raw = raw.replace(v, k)
        rowf = FT.add_relative_type_features(sfc[sfc.service == top])
        pred_type = m["classifier"].predict(rowf[m["classifier_features"]])[0]
        logs = ""
        if top == r.root_cause_service and " ; journaux : " in hist_i.loc[r.case, "evidence"]:
            logs = " ; journaux : " + hist_i.loc[r.case, "evidence"].split(" ; journaux : ", 1)[1]
        queries = {"brute": f"Service {top} : {raw}{logs}.", "francais": f"Service {top} : {fr}{logs}.",
                   "hybride": f"Panne probable : {TYPE_FR[pred_type]}. Service {top} : {fr}{logs}."}
        st = {"system": r.system, "case": r.case}
        for qn, q in queries.items():
            rb = index.search(q, k=2, kind="runbook")
            inc = index.search(q, k=3, kind="incident", exclude=lambda d: strict_filter(st, d))
            rbc = [rb_class.get(d.doc_id.split("#")[0]) for d, _ in rb]
            incc = [FT.fault_class(d.meta["fault"]) for d, _ in inc]
            rows.append({"case": r.case, "suite": r.suite, "system": r.system, "y": y, "query": qn,
                         "top_ok": top == r.root_cause_service, "classifier_ok": pred_type == y,
                         "runbook_hit1": rbc[0] == y, "runbook_hit2": y in rbc,
                         "runbook_family_hit1": family.get(rbc[0]) == family[y],
                         "incident_type_hit3": y in incc, "incident_family_hit3": family[y] in {family[c] for c in incc}})
    return pd.DataFrame(rows)


def sample_cases(idx: pd.DataFrame, n: int, seed: int = 0) -> pd.DataFrame:
    """Échantillon stratifié : une répétition tirée au hasard par (système, service, panne) dans
    RE2 et RE3, puis tirage proportionnel à la taille de chaque suite."""
    pool = idx[idx.suite.isin(["RE2", "RE3"])].copy()
    pool["group"] = pool.case.map(group_of)
    rng = np.random.default_rng(seed)
    first = pool.loc[[rng.choice(g.index) for _, g in pool.groupby("group")]]
    if len(first) > n:
        keep = []
        for suite, g in first.groupby("suite"):
            k = min(len(g), int(round(n * len(g) / len(first))))
            keep += list(rng.choice(g.index, size=k, replace=False))
        first = first.loc[keep]
    return first.sort_values("case").reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval", action="store_true")
    ap.add_argument("--llm", default=None)
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--mode", default="arbitrer", choices=["arbitrer", "expliquer"])
    args = ap.parse_args()

    idx = D.case_index()
    sf = pd.read_parquet(C.PROCESSED_DIR / "service_features.parquet").sort_values(["case", "service"]).reset_index(drop=True)
    mf = pd.read_parquet(C.PROCESSED_DIR / "metric_features.parquet")
    hist = build_history(idx, mf)
    index = make_index(hist)
    models = loso_models(sf)

    if args.retrieval:
        ret = retrieval_eval(idx, sf, mf, hist, index, models)
        ret.to_csv(C.TABLE_DIR / "retrieval_eval_cases.csv", index=False)
        cols = ["runbook_hit1", "runbook_hit2", "runbook_family_hit1", "incident_type_hit3", "incident_family_hit3"]
        summ = ret.groupby(["query", "suite"])[cols].mean().round(3).reset_index()
        tot = ret.groupby("query")[cols].mean().round(3).reset_index().assign(suite="Total")
        summ = pd.concat([summ, tot], ignore_index=True)
        summ.to_csv(C.TABLE_DIR / "retrieval_eval_summary.csv", index=False)
        print(summ, flush=True)
        if not args.llm:
            return

    from src.llm import LlamaCppLLM
    llm = LlamaCppLLM(args.llm, n_threads=args.threads)
    cases = sample_cases(idx, args.n)
    out_path = OUT_DIR / (f"agent_eval_{llm.name}.jsonl" if args.mode == "arbitrer" else f"agent_explain_{llm.name}.jsonl")
    done = set()
    if out_path.exists():
        done = {json.loads(l)["case"] for l in out_path.read_text().splitlines()}
    agents = {s: IncidentAgent(models[s], index, llm, history_filter=strict_filter, mode=args.mode) for s in models}
    with open(out_path, "a") as f:
        for r in cases.itertuples(index=False):
            if r.case in done:
                continue
            st = time.time()
            res = agents[r.system].run(r.case, r.system, int(r.inject_time), sf[sf.case == r.case].copy(),
                                       mf[mf.case == r.case].copy(), D.read_logs(r.case))
            d = res["diagnosis"]
            rec = {"case": r.case, "suite": r.suite, "system": r.system, "true_service": r.root_cause_service,
                   "true_type": FT.fault_class(r.fault), "ranker_top1": res["candidates"][0]["service"],
                   "ranker_rank_true": next((c["rang"] for c in res["candidates"] if c["service"] == r.root_cause_service), None),
                   "classifier_top1": next(iter(res["fault_proba"][res["candidates"][0]["service"]])),
                   "agent_service": d["service"], "agent_type": d["type_panne"], "confidence": d.get("confiance"),
                   "guardrail": res.get("guardrail", []), "json_ok": bool(parse_ok(res["llm_raw"])),
                   "seconds": time.time() - st, "timings": res["timings"], "report": res["report"],
                   "numbers_faithful": numbers_faithfulness(d.get("justification", ""), agents[r.system].build_messages(res)[1]["content"]),
                   "llm_raw": res["llm_raw"]}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(r.case, rec["agent_service"] == r.root_cause_service, rec["agent_type"], rec["true_type"],
                  round(rec["seconds"]), "s", flush=True)


def numbers_faithfulness(text: str, prompt: str) -> float | None:
    """Part des nombres cités dans la justification qui figurent dans les preuves fournies."""
    import re
    norm = lambda x: x.replace(",", ".").lstrip("+").rstrip(".")
    nums = [norm(n) for n in re.findall(r"[-+]?\d+(?:[.,]\d+)?", str(text)) if len(norm(n).replace(".", "")) >= 2]
    if not nums:
        return None
    pool = {norm(n) for n in re.findall(r"[-+]?\d+(?:[.,]\d+)?", prompt)}
    return sum(n in pool for n in nums) / len(nums)


def parse_ok(raw: str) -> bool:
    from src.llm import parse_json
    return bool(parse_json(raw))


if __name__ == "__main__":
    main()

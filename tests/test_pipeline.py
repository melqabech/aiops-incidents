"""Tests rapides (sans les données RCAEval ni le LLM) : métriques, signature, détection,
journaux, recherche documentaire et graphe de l'agent avec un faux LLM."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import evaluation as E
from src.agent import IncidentAgent
from src.detection import anomaly_score
from src.features import metric_features, onset_seconds, service_features
from src.kb import Embedder, Index, incident_doc, load_markdown_docs
from src.logs import log_evidence, template


def synthetic_case(seed=0, n=600, root="cart", effect=8.0):
    """3 services ; panne CPU sur `root` à t0, propagée à la latence du frontend 20 s plus tard."""
    rng = np.random.default_rng(seed)
    t = np.arange(1_700_000_000, 1_700_000_000 + 2 * n)
    t0 = int(t[n])
    df = pd.DataFrame({"time": t})
    for s in ["frontend", "cart", "payment"]:
        for m in ["cpu", "mem", "latency"]:
            df[f"{s}_{m}"] = rng.normal(10, 1, len(t))
    df.loc[df.time >= t0, f"{root}_cpu"] += effect
    df.loc[df.time >= t0 + 20, "frontend_latency"] += effect / 2
    return df, t0


def test_metrics_definitions():
    pos = pd.Series([1, 2, None, 5, 3])
    assert E.ac_at(pos, 1) == 0.2
    assert E.ac_at(pos, 3) == 0.6
    assert abs(E.avg_at(pos, 5) - np.mean([0.2, 0.4, 0.6, 0.6, 0.8])) < 1e-12
    assert E.service_ranking(["a_cpu", "b_mem", "a_mem", "c-db_cpu"]) == ["a", "b", "c"]
    assert E.hit_positions(["b_latency", "a_cpu"], "a", "cpu", "RE2-OB") == (2, 2)
    assert E.fault_indicator("disk", "RE1-OB") == "latency"


def test_paired_comparison_detects_improvement():
    a = pd.Series([2] * 50 + [1] * 50)
    b = pd.Series([1] * 100)
    c = E.paired_comparison(a, b)
    assert c["b_only_correct"] == 50 and c["a_only_correct"] == 0 and c["p_mcnemar"] < 1e-6


def test_signature_finds_root_and_onset():
    df, t0 = synthetic_case()
    mf = metric_features(df, t0)
    sf = service_features(mf)
    assert sf.sort_values("z_med", ascending=False).iloc[0]["service"] == "cart"
    cart_on = mf.loc[mf.metric == "cart_cpu", "onset"].iloc[0]
    front_on = mf.loc[mf.metric == "frontend_latency", "onset"].iloc[0]
    assert cart_on < front_on          # la cause précède l'effet
    assert onset_seconds(np.r_[np.zeros(10), np.full(10, 9.0)]) == 10


def test_detection_score_rises_after_fault():
    df, t0 = synthetic_case(effect=20)
    s = anomaly_score(df)
    pre = s[(s.time < t0) & s.score.notna()].score.max()
    post = s[(s.time >= t0 + 15) & (s.time < t0 + 60)].score.max()
    assert post > pre


def test_log_templates_and_evidence():
    assert template("2024-01-01 10:00:00 took 35 ms id=1a2b3c4d5e6f7a8b") == "<TS> took <N> ms id=<HEX>"
    t0 = 1000
    logs = pd.DataFrame({
        "timestamp": list(range(900, 1100)),
        "container_name": ["cart"] * 200,
        "message": ["request ok"] * 100 + ["java.lang.NullPointerException at Cart.get"] * 100,
    })
    ev = log_evidence(logs, t0)
    row = ev.iloc[0]
    assert row["service"] == "cart" and row["err_after"] == 100 and row["n_new_templates"] >= 1


def test_knowledge_base_and_retrieval():
    docs = load_markdown_docs()
    assert {d.meta.get("id") for d in docs} >= {"RB-CPU", "RB-MEM", "RB-CODE", "ARCH-OB"}
    docs.append(incident_doc("re2ob_cart_mem_1", "ob", "cart", "mem", "mémoire en hausse"))
    idx = Index(docs, Embedder(model_name=None))       # TF-IDF : pas de téléchargement
    hits = idx.search("fuite mémoire OutOfMemoryError redémarrage OOMKilled", k=1, kind="runbook")
    assert hits[0][0].doc_id.startswith("RB-MEM")


class FakeLLM:
    name = "fake"

    def __init__(self, answer):
        self.answer = answer

    def chat(self, messages, max_tokens=400, json_mode=True):
        assert "Candidats" in messages[1]["content"]
        return json.dumps(self.answer)


def _fake_models(sf):
    class Ranker:
        def predict(self, X):
            return X["z_med"].to_numpy()

    class Clf:
        classes_ = np.array(["code", "cpu", "mem"])

        def predict_proba(self, X):
            return np.tile([0.1, 0.8, 0.1], (len(X), 1))

    return {"ranker": Ranker(), "ranker_features": ["z_med"], "classifier": Clf(), "classifier_features": ["z_med"]}


@pytest.mark.parametrize("answer,expected,flag", [
    ({"service": "cart", "type_panne": "cpu", "confiance": 0.9, "justification": "CPU.", "actions": ["a"]}, "cart", False),
    ({"service": "inconnu", "type_panne": "cpu"}, "cart", True),     # garde-fou : hors candidats
])
def test_agent_graph_and_guardrails(answer, expected, flag):
    df, t0 = synthetic_case()
    mf = metric_features(df, t0)
    sf = service_features(mf)
    index = Index(load_markdown_docs(), Embedder(model_name=None))
    agent = IncidentAgent(_fake_models(sf), index, FakeLLM(answer))
    st = agent.run("test_cart_cpu_1", "ob", t0, sf, mf, None)
    assert st["diagnosis"]["service"] == expected
    assert bool(st["guardrail"]) == flag
    assert "# Post-mortem" in st["report"] and "RB-CPU" in st["report"]

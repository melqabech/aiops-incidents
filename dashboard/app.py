"""Tableau de bord AIOps (Streamlit) : résultats du benchmark et analyse d'un incident.

    streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from src import config as C
from src import data as D

st.set_page_config(page_title="AIOps : analyse d'incidents", layout="wide")
st.title("AIOps : détecter, expliquer et documenter les incidents")
st.caption("Benchmark RCAEval : 735 pannes injectées dans 3 applications microservices (Online Boutique, Sock Shop, Train Ticket).")

RES = json.loads((C.REPORTS_DIR / "results.json").read_text()) if (C.REPORTS_DIR / "results.json").exists() else {}
tab1, tab2, tab3 = st.tabs(["Résultats", "Analyser un incident", "Agent et recherche documentaire"])

with tab1:
    c1, c2, c3 = st.columns(3)
    rca = RES.get("rca", {}).get("by_suite", {})
    for col, suite in zip([c1, c2, c3], ["RE1", "RE2", "RE3"]):
        r = rca.get(suite, {})
        ours, baro = r.get("ranker", {}).get("AC@1"), r.get("baro", {}).get("AC@1")
        if ours is not None:
            col.metric(f"{suite} : bon service en 1re position", f"{ours:.0%}",
                       f"{(ours - baro) * 100:+.0f} pts vs BARO" if baro is not None else None)
    for fig in ["02_rca_benchmark.png", "03_rca_by_fault.png", "05_detection.png", "06_rca_vs_delay.png",
                "07_fault_type_confusion.png"]:
        p = C.FIG_DIR / fig
        if p.exists():
            st.image(str(p))
    p = C.TABLE_DIR / "rca_benchmark_by_suite.csv"
    if p.exists():
        st.dataframe(pd.read_csv(p), use_container_width=True)

with tab2:
    idx = D.case_index()
    c1, c2, c3 = st.columns(3)
    system = c1.selectbox("Système", ["ob", "ss", "tt"], format_func=lambda s: C.SYSTEMS[s]["name"])
    suite = c2.selectbox("Suite", ["RE2", "RE3", "RE1"])
    cases = idx[(idx.system == system) & (idx.suite == suite)]["case"].tolist()
    case = c3.selectbox("Incident", cases)
    use_llm = st.checkbox("Diagnostic par le LLM local (plus lent : environ 1 min sur CPU)", value=False)
    if st.button("Analyser"):
        from src import service as S
        with st.spinner("Analyse en cours…"):
            out = S.analyze_case(case, use_llm=use_llm)
        t = out["truth"]
        d = out["diagnosis"]
        ok = d["service"] == t["service"]
        st.subheader(f"Cause proposée : {d['service']} ({d['type_panne']})  {'✅' if ok else '❌'}")
        st.caption(f"Vérité (connue dans le benchmark) : {t['service']}, panne {t['fault']}")
        st.dataframe(pd.DataFrame(out["candidates"]), use_container_width=True)
        df = D.read_metrics(case)
        t0 = int(idx.set_index("case").loc[case, "inject_time"])
        w = D.window(df, t0)
        top = out["candidates"][0]["service"]
        cols = [c for c in w.columns if D.to_service(c) == top][:6]
        if cols:
            chart = w.assign(sec=w["time"] - t0).set_index("sec")[cols]
            st.line_chart(chart)
        st.markdown(out["report"])

with tab3:
    p = C.TABLE_DIR / "retrieval_eval_summary.csv"
    if p.exists():
        st.markdown("**Recherche documentaire (sans LLM)** : le runbook retrouvé correspond-il au type de panne ?")
        st.dataframe(pd.read_csv(p))
    p = C.TABLE_DIR / "agent_eval_summary.csv"
    if p.exists():
        st.markdown("**Agent complet (LLM local)** : statistique seul vs agent")
        st.dataframe(pd.read_csv(p))
    pm = sorted((C.REPORTS_DIR / "agent" / "postmortems").glob("*.md")) if (C.REPORTS_DIR / "agent" / "postmortems").exists() else []
    if pm:
        sel = st.selectbox("Exemple de post-mortem généré", pm, format_func=lambda p: p.stem)
        st.markdown(sel.read_text())

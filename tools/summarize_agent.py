"""Résume l'évaluation de l'agent : statistique seul vs agent (LLM local), garde-fous, coût en temps."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C

FAMILY = {"cpu": "res", "disk": "res", "delay": "net", "loss": "net", "mem": "mem", "socket": "sock", "code": "code"}


def main(path: Path):
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    d = pd.DataFrame(recs)
    d["ranker_ok"] = d.ranker_top1 == d.true_service
    d["agent_ok"] = d.agent_service == d.true_service
    d["clf_type_ok"] = d.classifier_top1 == d.true_type
    d["agent_type_ok"] = d.agent_type == d.true_type
    d["clf_family_ok"] = d.classifier_top1.map(FAMILY) == d.true_type.map(FAMILY)
    d["agent_family_ok"] = d.agent_type.map(FAMILY) == d.true_type.map(FAMILY)
    d["both_ok_stat"] = d.ranker_ok & d.clf_type_ok
    d["both_ok_agent"] = d.agent_ok & d.agent_type_ok
    d["changed_service"] = d.agent_service != d.ranker_top1
    d["guardrail_fired"] = d.guardrail.map(len) > 0
    d["llm_s"] = d.timings.map(lambda t: t.get("diagnostiquer", np.nan))

    def summ(g):
        return pd.Series({
            "n": len(g),
            "service_stat": g.ranker_ok.mean(), "service_agent": g.agent_ok.mean(),
            "type_stat": g.clf_type_ok.mean(), "type_agent": g.agent_type_ok.mean(),
            "famille_stat": g.clf_family_ok.mean(), "famille_agent": g.agent_family_ok.mean(),
            "service_et_type_stat": g.both_ok_stat.mean(), "service_et_type_agent": g.both_ok_agent.mean(),
            "agent_change_le_service": g.changed_service.mean(),
            "dont_correction_juste": (g.changed_service & g.agent_ok).sum() / max(g.changed_service.sum(), 1),
            "json_valide": g.json_ok.mean(), "garde_fou_declenche": g.guardrail_fired.mean(),
            "chiffres_fideles": g.numbers_faithful.dropna().mean() if g.numbers_faithful.notna().any() else np.nan,
            "secondes_llm_median": g.llm_s.median(),
        })

    out = pd.concat([d.groupby("suite").apply(summ, include_groups=False), summ(d).to_frame("Total").T])
    out = out.round(3).reset_index().rename(columns={"index": "suite"})
    out.to_csv(C.TABLE_DIR / "agent_eval_summary.csv", index=False)
    d.drop(columns=["report", "llm_raw", "timings"]).to_csv(C.TABLE_DIR / "agent_eval_cases.csv", index=False)

    # figure
    t = out.set_index("suite")
    t = t.loc[[s for s in ["RE2", "RE3", "Total"] if s in t.index]]
    fig, ax = plt.subplots(1, 2, figsize=(12, 4))
    x = np.arange(len(t))
    for a, (k1, k2, title) in zip(ax, [("service_stat", "service_agent", "Bon service en 1re réponse"),
                                       ("type_stat", "type_agent", "Bon type de panne (7 classes)")]):
        a.bar(x - 0.2, t[k1], 0.4, label="modèles statistiques seuls", color="#2a6f97")
        a.bar(x + 0.2, t[k2], 0.4, label="agent (statistique + RAG + LLM local)", color="#e07a5f")
        a.set_xticks(x)
        a.set_xticklabels([f"{i}\n(n={int(n)})" for i, n in zip(t.index, t.n)])
        a.set_ylim(0, 1)
        a.set_title(title)
    ax[0].legend(fontsize=8, loc="lower right")
    fig.suptitle(f"Agent LangGraph avec {path.stem.replace('agent_eval_', '')} sur CPU : incidents de systèmes jamais vus", fontsize=10)
    fig.tight_layout()
    fig.savefig(C.FIG_DIR / "08_agent_vs_statistique.png", bbox_inches="tight")
    plt.close(fig)

    # exemples de post-mortems : un par suite, réussis, et un cas où l'agent corrige ou se trompe
    pm = C.REPORTS_DIR / "agent" / "postmortems"
    pm.mkdir(parents=True, exist_ok=True)
    picks = []
    for suite in ["RE2", "RE3"]:
        ok = d[(d.suite == suite) & d.both_ok_agent]
        if len(ok):
            picks.append(ok.iloc[0])
    for cond in [d.changed_service & d.agent_ok, d.changed_service & ~d.agent_ok, ~d.agent_ok & ~d.changed_service]:
        if cond.any():
            picks.append(d[cond].iloc[0])
    for r in picks:
        head = (f"> Évaluation : vrai service `{r.true_service}` ({r.true_type}) ; modèle statistique `{r.ranker_top1}` ; "
                f"agent `{r.agent_service}` ({r.agent_type}).\n\n")
        (pm / f"{r.case}.md").write_text(head + r.report, encoding="utf-8")

    res_path = C.REPORTS_DIR / "results.json"
    res = json.loads(res_path.read_text())
    res["agent"] = {**res.get("agent", {}), "llm": path.stem.replace("agent_eval_", ""), "summary": out.to_dict(orient="records")}
    res_path.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(out.to_string())


def summarize_explain(path: Path):
    """Mode « expliquer » : service et type imposés par les modèles statistiques, le LLM rédige.
    On mesure ce qui reste du ressort du LLM : JSON valide, fidélité des chiffres, désaccord exprimé, temps."""
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    d = pd.DataFrame(recs)

    def llm_choice(raw):
        try:
            j = json.loads(raw)
            return j.get("service"), j.get("type_panne")
        except Exception:
            return None, None

    ch = d.llm_raw.map(llm_choice)
    d["llm_service"], d["llm_type"] = ch.map(lambda c: c[0]), ch.map(lambda c: c[1])
    d["desaccord"] = (d.llm_service != d.ranker_top1) | (d.llm_type != d.classifier_top1)
    out = {
        "n": int(len(d)),
        "json_valide": float(d.json_ok.mean()),
        "chiffres_fideles": float(d.numbers_faithful.dropna().mean()),
        "llm_en_desaccord": float(d.desaccord.mean()),
        "service_final_juste": float((d.agent_service == d.true_service).mean()),
        "secondes_llm_median": float(d.timings.map(lambda t: t.get("diagnostiquer", np.nan)).median()),
        "secondes_total_median": float(d.seconds.median()),
    }
    pd.Series(out).to_frame("valeur").to_csv(C.TABLE_DIR / "agent_explain_summary.csv")
    res_path = C.REPORTS_DIR / "results.json"
    res = json.loads(res_path.read_text())
    res.setdefault("agent", {})["expliquer"] = out
    res_path.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(out)


if __name__ == "__main__":
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((C.REPORTS_DIR / "agent").glob("agent_eval_*.jsonl"))[0]
    if p.name.startswith("agent_explain_"):
        summarize_explain(p)
    else:
        main(p)

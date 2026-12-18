"""Pipeline AIOps sur RCAEval : audit, détection, cause racine, type de panne, modèles finaux.

Usage :
    python run_pipeline.py                 # toutes les étapes (références RCAEval en cache)
    python run_pipeline.py --steps rca     # une ou plusieurs étapes
Étapes : audit, baselines, features, rca, detection, delay, fault_type, final
L'évaluation de l'agent LLM est à part : python tools/eval_agent.py
"""
from __future__ import annotations

import argparse
import json
import time
import warnings

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config as C
from src import data as D
from src import evaluation as E
from src import fault_type as FT
from src import rca as R
from src.baselines import BASELINES, load_ranks, run_baseline

warnings.filterwarnings("ignore")
PAL = ["#2a6f97", "#e07a5f", "#3d405b", "#81b29a", "#f2cc8f", "#9c6644", "#6d597a", "#b56576", "#577590", "#43aa8b"]
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.alpha": 0.3, "font.size": 9.5, "axes.titleweight": "bold",
                     "axes.prop_cycle": matplotlib.cycler(color=PAL)})
T0 = time.time()
RESULTS_PATH = C.REPORTS_DIR / "results.json"
RES = json.loads(RESULTS_PATH.read_text()) if RESULTS_PATH.exists() else {}

METHOD_LABELS = {
    "dummy": "Hasard",
    "nsigma": "N-sigma",
    "baro": "BARO (FSE 2024)",
    "e_diagnosis": "ε-Diagnosis",
    "circa": "CIRCA (KDD 2022)",
    "pc_pagerank": "PC + PageRank",
    "granger_pagerank": "Granger + PageRank",
    "zmed_rule": "Règle : déviation médiane",
    "ranker": "Classement appris (LambdaRank)",
}
SYS_LABEL = {k: v["name"] for k, v in C.SYSTEMS.items()}


def log(m):
    print(f"[{time.time() - T0:7.1f}s] {m}", flush=True)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(C.FIG_DIR / name, bbox_inches="tight")
    plt.close(fig)


def tab(df, name):
    df.to_csv(C.TABLE_DIR / f"{name}.csv", index=False)
    return df


def r3(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 3)


# ---------------------------------------------------------------- audit
def step_audit(idx):
    log("audit des données")
    t = idx.groupby(["suite", "dataset"]).agg(
        cas=("case", "size"), services_racine=("root_cause_service", "nunique"),
        pannes=("fault", lambda s: ", ".join(sorted(s.unique()))),
        indicateurs_median=("n_metrics", "median"), minutes_avant=("normal_timesteps", lambda s: s.median() / 60),
        minutes_apres=("faulty_timesteps", lambda s: s.median() / 60), avec_logs=("has_logs", "mean"),
    ).reset_index()
    tab(t, "data_overview")
    RES["data"] = {"n_cases": int(len(idx)), "by_suite": idx.groupby("suite").size().to_dict(),
                   "faults": sorted(idx["fault"].unique().tolist()),
                   "n_metrics_range": [int(idx.n_metrics.min()), int(idx.n_metrics.max())]}
    # figure : un incident vu par ses indicateurs
    case = "re2ob_checkoutservice_mem_1"
    df = D.read_metrics(case)
    t0 = D.read_inject_time(case)
    w = D.window(df, t0)
    cols = ["checkoutservice_mem", "checkoutservice_latency", "frontend_latency", "currencyservice_cpu"]
    fig, ax = plt.subplots(len(cols), 1, figsize=(10, 6.5), sharex=True)
    for a, c in zip(ax, cols):
        if c in w:
            a.plot(w["time"] - t0, w[c], lw=0.9)
        a.axvline(0, color="#e07a5f", ls="--", lw=1)
        a.set_ylabel(c.replace("_", "\n"), fontsize=8)
    ax[0].set_title("Un incident RCAEval (fuite mémoire sur checkoutservice) : la cause et ses effets")
    ax[-1].set_xlabel("Secondes par rapport à l'injection de la panne")
    save(fig, "01_exemple_incident.png")


# ---------------------------------------------------------------- baselines
def step_baselines(idx):
    for m in BASELINES:
        log(f"référence {m}")
        run_baseline(m, idx)


def baseline_positions(idx) -> pd.DataFrame:
    rows = []
    for m in BASELINES:
        ranks = load_ranks(m)
        for r in idx.itertuples(index=False):
            rr = ranks.get(r.case)
            if rr is None:
                continue
            ps, pm = E.hit_positions(rr["ranks"], r.root_cause_service, r.fault, r.dataset)
            rows.append({"case": r.case, "method": m, "pos_service": ps, "pos_metric": pm,
                         "seconds": rr["seconds"], "failed": rr["error"] is not None})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- RCA
def step_rca(idx):
    log("cause racine : références + règle + classement appris (système jamais vu)")
    sf = pd.read_parquet(C.PROCESSED_DIR / "service_features.parquet").sort_values(["case", "service"]).reset_index(drop=True)
    mf = pd.read_parquet(C.PROCESSED_DIR / "metric_features.parquet")
    meta = idx.set_index("case")[["dataset", "suite", "system", "fault", "root_cause_service"]]

    pos = baseline_positions(idx)
    # règle simple : déviation médiane la plus forte
    p_rule = R.positions(sf, sf["z_med"].to_numpy())
    # classement appris, prédit pour chaque système par un modèle entraîné sur les deux autres
    seeds = [42, 7, 123, 2024, 99]
    seed_preds = []
    for s in seeds:
        seed_preds.append(R.grouped_predict(sf, "system", seed=s))
    p_rank = R.positions(sf, seed_preds[0])
    sf["ranker_score"] = seed_preds[0]

    # classement fin (service + indicateur) pour la règle et le modèle
    fine = {}
    for name, score in [("zmed_rule", sf["z_med"]), ("ranker", sf["ranker_score"])]:
        rows = []
        for case, g in sf.assign(_s=score).groupby("case"):
            services = g.sort_values(["_s", "service"], ascending=[False, True])["service"].tolist()
            ranks = R.metric_ranking(mf[mf["case"] == case], services)
            m = meta.loc[case]
            rows.append({"case": case, "pos_metric": E.hit_positions(ranks, m.root_cause_service, m.fault, m.dataset)[1]})
        fine[name] = pd.DataFrame(rows).set_index("case")["pos_metric"]

    own = pd.concat([
        pd.DataFrame({"case": p_rule.index, "method": "zmed_rule", "pos_service": p_rule.values}),
        pd.DataFrame({"case": p_rank.index, "method": "ranker", "pos_service": p_rank.values}),
    ])
    own["pos_metric"] = [fine[m].get(c) for c, m in zip(own["case"], own["method"])]
    allpos = pd.concat([pos, own], ignore_index=True).merge(meta.reset_index(), on="case")
    allpos.to_parquet(C.PROCESSED_DIR / "rca_positions.parquet", index=False)

    # tableau principal : par suite, méthodes évaluées sur tous les cas de la suite
    rows = []
    for (m, suite), g in allpos.groupby(["method", "suite"]):
        n_suite = int((idx["suite"] == suite).sum())
        cov = len(g) / n_suite
        ci = E.bootstrap_ci(E.case_avg5(g["pos_service"]).to_numpy())
        rows.append({"methode": METHOD_LABELS[m], "method": m, "suite": suite, "n": len(g), "couverture": round(cov, 3),
                     "AC@1": E.ac_at(g.pos_service, 1), "AC@3": E.ac_at(g.pos_service, 3),
                     "Avg@5": E.avg_at(g.pos_service), "Avg@5_ic_bas": ci[0], "Avg@5_ic_haut": ci[1],
                     "AC@1_indicateur": E.ac_at(g.pos_metric, 1) if suite != "RE3" else np.nan,
                     "secondes_par_cas": g["seconds"].mean() if "seconds" in g and g["seconds"].notna().any() else np.nan})
    bench = tab(pd.DataFrame(rows).round(3), "rca_benchmark_by_suite")
    by_sys = []
    for (m, ds), g in allpos.groupby(["method", "dataset"]):
        by_sys.append({"method": m, "dataset": ds, "n": len(g), "AC@1": E.ac_at(g.pos_service, 1),
                       "AC@3": E.ac_at(g.pos_service, 3), "Avg@5": E.avg_at(g.pos_service)})
    by_sys = tab(pd.DataFrame(by_sys).round(3), "rca_benchmark_by_dataset")
    by_fault = []
    for (m, f), g in allpos.groupby(["method", "fault"]):
        by_fault.append({"method": m, "fault": f, "n": len(g), "AC@1": E.ac_at(g.pos_service, 1), "Avg@5": E.avg_at(g.pos_service)})
    by_fault = tab(pd.DataFrame(by_fault).round(3), "rca_benchmark_by_fault")

    # comparaisons appariées (mêmes cas)
    comp = []
    wide = allpos.pivot_table(index="case", columns="method", values="pos_service", aggfunc="first")
    for ref in ["baro", "nsigma", "circa", "zmed_rule"]:
        for suite in ["RE1", "RE2", "RE3"]:
            cases = meta[meta.suite == suite].index
            w = wide.loc[wide.index.isin(cases)].dropna(subset=[ref], how="any") if ref in wide else None
            if w is None or len(w) == 0:
                continue
            c = E.paired_comparison(w[ref], w["ranker"])
            comp.append({"reference": ref, "suite": suite, "n": len(w), **c})
    comp = tab(pd.DataFrame(comp).round(4), "rca_paired_tests")

    # stabilité selon la graine
    seed_rows = []
    for s, pr in zip(seeds, seed_preds):
        p = R.positions(sf, pr)
        for suite in ["RE1", "RE2", "RE3"]:
            pp = p[p.index.isin(meta[meta.suite == suite].index)]
            seed_rows.append({"seed": s, "suite": suite, "AC@1": E.ac_at(pp, 1), "Avg@5": E.avg_at(pp)})
    seeds_t = tab(pd.DataFrame(seed_rows).round(3), "rca_seed_stability")

    # transfert : entraîné sur RE1 des autres systèmes, testé sur RE2 / RE3 du système exclu
    feats = R.feature_columns(sf)
    tr_rows = []
    for s in ["ob", "ss", "tt"]:
        tr = sf[(sf.system != s) & (sf.suite == "RE1")]
        te = sf[(sf.system == s) & (sf.suite != "RE1")]
        pr = R.fit_ranker(tr, feats).predict(te[feats])
        p = R.positions(te, pr)
        for suite in ["RE2", "RE3"]:
            pp = p[p.index.isin(meta[(meta.suite == suite) & (meta.system == s)].index)]
            tr_rows.append({"test_system": s, "suite": suite, "n": len(pp), "AC@1": E.ac_at(pp, 1), "Avg@5": E.avg_at(pp)})
    transfer = pd.DataFrame(tr_rows)
    tsum = transfer.groupby("suite").apply(lambda g: pd.Series({
        "n": g.n.sum(), "AC@1": np.average(g["AC@1"], weights=g.n), "Avg@5": np.average(g["Avg@5"], weights=g.n)}),
        include_groups=False).reset_index()
    tab(tsum.round(3), "rca_transfer_re1_to_new_faults")

    # importance des variables (gain moyen, modèles par système)
    imps = []
    for s in ["ob", "ss", "tt"]:
        m = R.fit_ranker(sf[sf.system != s], feats)
        imps.append(pd.Series(m.booster_.feature_importance("gain"), index=feats))
    imp = (sum(imps) / sum(imps).sum()).sort_values(ascending=False)
    tab(imp.rename("gain").reset_index().rename(columns={"index": "variable"}).round(4), "rca_feature_importance")

    # figures
    order = ["dummy", "nsigma", "e_diagnosis", "granger_pagerank", "pc_pagerank", "circa", "baro", "zmed_rule", "ranker"]
    fig, ax = plt.subplots(1, 3, figsize=(14, 4.6), sharey=True)
    for a, suite in zip(ax, ["RE1", "RE2", "RE3"]):
        b = bench[bench.suite == suite].set_index("method").reindex(order).dropna(subset=["AC@1"])
        y = np.arange(len(b))
        a.barh(y - 0.2, b["AC@1"], 0.4, label="AC@1 (1er candidat juste)", color=PAL[0])
        a.barh(y + 0.2, b["Avg@5"], 0.4, label="Avg@5", color=PAL[3])
        a.set_yticks(y)
        a.set_yticklabels([METHOD_LABELS[m] + ("*" if b.loc[m, "couverture"] < 0.99 else "") for m in b.index])
        a.set_xlim(0, 1)
        a.set_title({"RE1": "RE1 : métriques (375 cas)", "RE2": "RE2 : multi-sources (270 cas)",
                     "RE3": "RE3 : fautes de code (90 cas)"}[suite])
    ax[0].legend(loc="lower right", fontsize=8)
    fig.suptitle("Localisation du service fautif sur un système jamais vu (* : méthode lancée sur Online Boutique et Sock Shop seulement)",
                 fontsize=10)
    save(fig, "02_rca_benchmark.png")

    fig, ax = plt.subplots(figsize=(9, 4))
    bf = by_fault[by_fault.method.isin(["baro", "circa", "ranker"])].pivot(index="fault", columns="method", values="AC@1")
    bf = bf.reindex(["cpu", "mem", "disk", "delay", "loss", "socket", "f1", "f2", "f3", "f4", "f5"])
    bf.columns = [METHOD_LABELS[c] for c in bf.columns]
    bf.plot.bar(ax=ax, width=0.8)
    ax.set_ylabel("AC@1")
    ax.set_xlabel("Type de panne injectée")
    ax.set_title("Où le classement appris gagne : par type de panne")
    ax.legend(fontsize=8)
    save(fig, "03_rca_by_fault.png")

    fig, ax = plt.subplots(figsize=(7, 5))
    top = imp.head(15)[::-1]
    ax.barh(top.index, top.values, color=PAL[0])
    ax.set_title("Ce qui fait le classement (gain LightGBM, 15 premières variables)")
    save(fig, "04_rca_feature_importance.png")

    get = lambda m, s, k: r3(bench[(bench.method == m) & (bench.suite == s)][k].iloc[0]) if len(bench[(bench.method == m) & (bench.suite == s)]) else None
    RES["rca"] = {
        "protocol": "fenêtre de 10 min avant/après l'injection (main.py RCAEval) ; classement appris évalué système par système (entraîné sur les 2 autres)",
        "by_suite": {s: {m: {"AC@1": get(m, s, "AC@1"), "AC@3": get(m, s, "AC@3"), "Avg@5": get(m, s, "Avg@5"),
                             "coverage": get(m, s, "couverture")} for m in order} for s in ["RE1", "RE2", "RE3"]},
        "paired_tests": comp.to_dict(orient="records"),
        "seed_stability": {su: {"AC@1_mean": r3(g["AC@1"].mean()), "AC@1_sd": r3(g["AC@1"].std()),
                                "Avg@5_mean": r3(g["Avg@5"].mean()), "Avg@5_sd": r3(g["Avg@5"].std())}
                           for su, g in seeds_t.groupby("suite")},
        "transfer_re1_only": tsum.round(3).to_dict(orient="records"),
        "top_features": imp.head(8).round(3).to_dict(),
    }
    sf[["case", "service", "ranker_score"]].to_parquet(C.PROCESSED_DIR / "ranker_scores_loso.parquet", index=False)


# ---------------------------------------------------------------- détection
def step_detection(idx):
    log("détection en ligne (seuil calibré sur l'historique du même système, autres pannes)")
    sc = pd.read_parquet(C.PROCESSED_DIR / "anomaly_scores.parquet")
    meta = idx.set_index("case")
    rows = []
    for case, g in sc.groupby("case"):
        t0 = int(meta.loc[case, "inject_time"])
        pre = g[(g.time < t0) & g.score.notna()]
        post = g[(g.time >= t0) & (g.time < t0 + 300)]
        rows.append({"case": case, "system": meta.loc[case, "system"], "suite": meta.loc[case, "suite"],
                     "fault": meta.loc[case, "fault"], "group": case.rsplit("_", 1)[0],
                     "pre_max": pre.score.max() if len(pre) else np.nan, "pre_seconds": len(pre),
                     "post": post[["time", "score"]].to_numpy()})
    d = pd.DataFrame(rows)
    out = []
    for target in [0.05, 0.10, 0.20]:
        for case_row in d.itertuples():
            ref = d[(d.system == case_row.system) & (d.group != case_row.group)]
            th = float(np.quantile(ref.pre_max.fillna(0), 1 - target))
            post = case_row.post
            hit = post[post[:, 1] > th] if len(post) else post
            out.append({"target_fa": target, "case": case_row.case, "system": case_row.system, "suite": case_row.suite,
                        "fault": case_row.fault, "threshold": th,
                        "false_alarm": bool(case_row.pre_max > th) if not np.isnan(case_row.pre_max) else False,
                        "pre_seconds": case_row.pre_seconds,
                        "detected": len(hit) > 0, "delay_s": float(hit[0, 0] - post[0, 0]) if len(hit) else np.nan})
    det = pd.DataFrame(out)
    det.to_parquet(C.PROCESSED_DIR / "detection_results.parquet", index=False)
    summ = det.groupby(["target_fa", "system"]).agg(
        cas=("case", "size"), fausses_alertes=("false_alarm", "mean"), detection_5min=("detected", "mean"),
        delai_median_s=("delay_s", "median"), minutes_normales_par_cas=("pre_seconds", lambda s: s.mean() / 60)).reset_index()
    tab(summ.round(3), "detection_by_system")
    fsum = det[det.target_fa == 0.10].groupby("fault").agg(detection_5min=("detected", "mean"),
                                                           delai_median_s=("delay_s", "median")).reset_index()
    tab(fsum.round(3), "detection_by_fault")
    # figure : score d'un cas
    case = "re2ob_checkoutservice_mem_1"
    g = sc[sc.case == case]
    t0 = int(meta.loc[case, "inject_time"])
    th = det[(det.case == case) & (det.target_fa == 0.10)].threshold.iloc[0]
    fig, ax = plt.subplots(1, 2, figsize=(13, 3.8))
    ax[0].plot(g.time - t0, g.score, lw=0.9)
    ax[0].axvline(0, color="#e07a5f", ls="--", label="injection")
    ax[0].axhline(th, color="#3d405b", ls=":", label="seuil (10 % de fausses alertes)")
    ax[0].set_title("Score d'anomalie seconde par seconde (un cas)")
    ax[0].set_xlabel("Secondes par rapport à l'injection")
    ax[0].legend(fontsize=8)
    s10 = summ[summ.target_fa == 0.10].set_index("system")
    x = np.arange(3)
    ax[1].bar(x - 0.2, s10["detection_5min"], 0.4, label="détectée en moins de 5 min")
    ax[1].bar(x + 0.2, s10["fausses_alertes"], 0.4, label="fausse alerte avant la panne")
    ax[1].set_xticks(x)
    ax[1].set_xticklabels([SYS_LABEL[s] for s in s10.index])
    ax[1].set_ylim(0, 1)
    ax[1].set_title("Détecter sans connaître l'instant de la panne")
    ax[1].legend(fontsize=8)
    save(fig, "05_detection.png")
    RES["detection"] = {
        "method": "score = moyenne des 3 indicateurs les plus déviants (z robuste glissant 120 s, lissé 10 s) ; seuil = quantile des maxima des périodes normales d'autres pannes du même système",
        "by_system_target10": s10[["fausses_alertes", "detection_5min", "delai_median_s"]].round(3).to_dict(orient="index"),
        "overall_target10": {k: r3(v) for k, v in det[det.target_fa == 0.10][["false_alarm", "detected", "delay_s"]].agg(
            {"false_alarm": "mean", "detected": "mean", "delay_s": "median"}).items()},
    }


# ---------------------------------------------------------------- sensibilité au retard de détection
def step_delay(idx):
    log("sensibilité de la localisation à l'erreur sur l'instant de début")
    import RCAEval.e2e as e2e
    from concurrent.futures import ProcessPoolExecutor
    from tools.build_features import one as feat_one  # noqa

    deltas = [-60, -30, 0, 30, 60, 120]
    path = C.PROCESSED_DIR / "delay_features.parquet"
    if path.exists():
        allsf = pd.read_parquet(path)
    else:
        jobs = []
        for d in deltas:
            for r in idx.itertuples(index=False):
                jobs.append((r.case, r.dataset, r.system, r.suite, r.root_cause_service, r.fault, int(r.inject_time) + d))
        with ProcessPoolExecutor(4) as ex:
            res = list(ex.map(feat_one, jobs, chunksize=8))
        parts = []
        for (job, (mf, sf)) in zip(jobs, res):
            sf["delta"] = job[6] - int(idx.set_index("case").loc[job[0], "inject_time"])
            parts.append(sf)
        allsf = pd.concat(parts, ignore_index=True)
        allsf.to_parquet(path, index=False)
    base = allsf[allsf.delta == 0].sort_values(["case", "service"]).reset_index(drop=True)
    feats = R.feature_columns(base)
    models = {s: R.fit_ranker(base[base.system != s], feats) for s in ["ob", "ss", "tt"]}
    rows = []
    for d in deltas:
        sfd = allsf[allsf.delta == d].sort_values(["case", "service"]).reset_index(drop=True)
        pr = pd.Series(np.nan, index=sfd.index)
        for s, m in models.items():
            te = sfd[sfd.system == s]
            pr.loc[te.index] = m.predict(te[feats])
        for name, score in [("ranker", pr), ("zmax_baro_like", sfd["z_max"]), ("zmed_rule", sfd["z_med"])]:
            p = R.positions(sfd, score)
            rows.append({"delta_s": d, "method": name, "AC@1": E.ac_at(p, 1), "Avg@5": E.avg_at(p)})
    dl = tab(pd.DataFrame(rows).round(3), "rca_vs_detection_delay")
    fig, ax = plt.subplots(figsize=(7.5, 4))
    for (m, g), c in zip(dl.groupby("method"), PAL):
        ax.plot(g.delta_s, g["AC@1"], marker="o", label={"ranker": METHOD_LABELS["ranker"], "zmax_baro_like": "Score BARO (z max)",
                                                          "zmed_rule": METHOD_LABELS["zmed_rule"]}[m], color=c)
    ax.axvline(0, color="grey", lw=0.8)
    ax.set_xlabel("Erreur sur l'instant de début (s) : négatif = alerte trop tôt, positif = trop tard")
    ax.set_ylabel("AC@1 (735 cas)")
    ax.set_title("La localisation résiste-t-elle à une détection imparfaite ?")
    ax.legend(fontsize=8)
    save(fig, "06_rca_vs_delay.png")
    RES["delay_sensitivity"] = dl.to_dict(orient="records")


# ---------------------------------------------------------------- type de panne
def step_fault_type(idx):
    log("type de panne (système jamais vu)")
    sf = pd.read_parquet(C.PROCESSED_DIR / "service_features.parquet")
    loso = pd.read_parquet(C.PROCESSED_DIR / "ranker_scores_loso.parquet")
    sf = sf.merge(loso, on=["case", "service"])
    rows = FT.add_relative_type_features(sf[sf.label == 1].copy())
    rows["y"] = rows.fault.map(FT.fault_class)
    family = {"cpu": "ressources (CPU / disque)", "disk": "ressources (CPU / disque)", "delay": "réseau (délai / perte)",
              "loss": "réseau (délai / perte)", "mem": "mémoire", "socket": "sockets", "code": "code"}
    feats = FT.type_features(rows) + [c for c in rows.columns if c.startswith("share_")]
    pred = pd.Series(index=rows.index, dtype=object)
    proba_cols = None
    for s in ["ob", "ss", "tt"]:
        tr, te = rows[rows.system != s], rows[rows.system == s]
        m = FT.fit_classifier(tr[feats], tr.y)
        pred.loc[te.index] = m.predict(te[feats])
    rows["pred"] = pred
    from sklearn.metrics import accuracy_score, f1_score
    acc7 = accuracy_score(rows.y, rows.pred)
    f17 = f1_score(rows.y, rows.pred, average="macro")
    acc5 = accuracy_score(rows.y.map(family), rows.pred.map(family))
    cm = pd.crosstab(rows.y, rows.pred).reindex(index=FT.CLASSES, columns=FT.CLASSES, fill_value=0)
    tab(cm.reset_index().rename(columns={"y": "vraie_panne"}), "fault_type_confusion")
    # de bout en bout : type prédit sur le service classé premier
    top1 = sf.sort_values(["case", "ranker_score"], ascending=[True, False]).groupby("case").head(1)
    top1 = FT.add_relative_type_features(top1)
    top1["y"] = top1.fault.map(FT.fault_class)
    p2 = pd.Series(index=top1.index, dtype=object)
    for s in ["ob", "ss", "tt"]:
        tr, te = rows[rows.system != s], top1[top1.system == s]
        p2.loc[te.index] = FT.fit_classifier(tr[feats], tr.y).predict(te[feats])
    e2e_ok = ((top1.label == 1) & (p2 == top1.y)).mean()
    fig, ax = plt.subplots(figsize=(6.2, 5))
    cmn = cm.div(cm.sum(axis=1), axis=0)
    im = ax.imshow(cmn.values, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(FT.CLASSES)))
    ax.set_xticklabels(FT.CLASSES)
    ax.set_yticks(range(len(FT.CLASSES)))
    ax.set_yticklabels(FT.CLASSES)
    for i in range(len(FT.CLASSES)):
        for j in range(len(FT.CLASSES)):
            ax.text(j, i, int(cm.values[i, j]), ha="center", va="center", fontsize=8,
                    color="white" if cmn.values[i, j] > 0.5 else "black")
    ax.set_xlabel("Type prédit")
    ax.set_ylabel("Type réel")
    ax.set_title(f"Type de panne sur un système jamais vu\n(exactitude {acc7:.0%} ; {acc5:.0%} en 5 familles)")
    ax.grid(False)
    save(fig, "07_fault_type_confusion.png")
    RES["fault_type"] = {"accuracy_7": r3(acc7), "macro_f1_7": r3(f17), "accuracy_5_families": r3(acc5),
                         "end_to_end_service_and_type": r3(e2e_ok),
                         "main_confusions": "CPU <-> disque (RE1 n'a pas d'indicateur disque) ; délai <-> perte (les deux augmentent la latence)"}


# ---------------------------------------------------------------- modèles finaux
def step_final(idx):
    log("modèles finaux (tous les systèmes) pour l'API, l'agent et le tableau de bord")
    sf = pd.read_parquet(C.PROCESSED_DIR / "service_features.parquet").sort_values(["case", "service"]).reset_index(drop=True)
    feats = R.feature_columns(sf)
    ranker = R.fit_ranker(sf, feats)
    rows = FT.add_relative_type_features(sf[sf.label == 1].copy())
    rows["y"] = rows.fault.map(FT.fault_class)
    tfeats = FT.type_features(rows) + [c for c in rows.columns if c.startswith("share_")]
    clf = FT.fit_classifier(rows[tfeats], rows.y)
    joblib.dump({"ranker": ranker, "ranker_features": feats, "classifier": clf, "classifier_features": tfeats},
                C.MODELS_DIR / "aiops_models.joblib")


STEPS = ["audit", "baselines", "features", "rca", "detection", "delay", "fault_type", "final"]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", nargs="*", default=STEPS)
    args = ap.parse_args()
    idx = D.case_index()
    for st in args.steps:
        if st == "features":
            import subprocess, sys
            if not (C.PROCESSED_DIR / "service_features.parquet").exists():
                subprocess.run([sys.executable, "tools/build_features.py"], check=True)
            if not (C.PROCESSED_DIR / "anomaly_scores.parquet").exists():
                subprocess.run([sys.executable, "tools/build_scores.py"], check=True)
            continue
        globals()[f"step_{st}"](idx)
        RESULTS_PATH.write_text(json.dumps(RES, indent=2, ensure_ascii=False, default=str))
    log("terminé")

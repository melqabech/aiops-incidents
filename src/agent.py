"""Agent d'analyse d'incident (LangGraph) : localiser, qualifier, documenter.

Graphe :
    localiser -> qualifier -> journaux (si disponibles) -> rechercher -> diagnostiquer -> vérifier -> rapporter

- localiser   : classement appris des services suspects (modèle statistique, pas le LLM) ;
- qualifier   : probabilités du type de panne pour les premiers candidats ;
- journaux    : modèles de journaux nouveaux ou d'erreur après le début de l'incident ;
- rechercher  : runbooks, fiche d'architecture et incidents passés similaires (RAG) ;
- diagnostiquer : le LLM confronte les preuves et choisit service, type de panne, actions ;
- vérifier    : garde-fous (service parmi les candidats, type autorisé, JSON valide),
                sinon repli sur la réponse des modèles statistiques ;
- rapporter   : post-mortem en Markdown, avec les preuves et les sources citées.
"""
from __future__ import annotations

import time
from typing import Any, TypedDict

import numpy as np
import pandas as pd

from .config import FAULT_LABELS_FR, SYSTEMS
from .fault_type import CLASSES, add_relative_type_features
from .kb import Index
from .llm import parse_json
from .logs import log_evidence

N_CANDIDATES = 5
TYPE_FR = {"cpu": "saturation CPU", "mem": "mémoire", "disk": "disque (I/O)", "delay": "latence réseau",
           "loss": "perte de paquets", "socket": "épuisement des sockets", "code": "faute de code applicatif"}


RUNBOOK_OF = {"cpu": "RB-CPU", "mem": "RB-MEM", "disk": "RB-DISK", "delay": "RB-NET-DELAY",
              "loss": "RB-NET-LOSS", "socket": "RB-SOCKET", "code": "RB-CODE"}


class IncidentState(TypedDict, total=False):
    case: str
    system: str
    t0: int
    sf: pd.DataFrame            # signature par service
    mf: pd.DataFrame            # signature par indicateur
    logs: Any                   # DataFrame des journaux ou None
    candidates: list[dict]
    fault_proba: dict
    log_evidence: list[dict]
    retrieved: list[dict]
    llm_raw: str
    diagnosis: dict
    guardrail: list[str]
    report: str
    timings: dict


MTYPE_FR = {"cpu": "CPU", "mem": "mémoire", "diskio": "disque (I/O)", "socket": "sockets ouverts",
            "latency": "latence", "workload": "charge (requêtes)", "load": "charge (requêtes)", "error": "erreurs"}


def describe_service(svc: str, mf_case: pd.DataFrame, n: int = 3) -> str:
    sub = mf_case[mf_case["service"] == svc].copy()
    sub["force"] = sub[["z_q90", "z_absmax"]].min(axis=1)
    sub = sub.sort_values("force", ascending=False).head(n)
    parts = []
    for r in sub.itertuples():
        sens = "hausse" if r.z_med >= 0 else "baisse"
        parts.append(f"{MTYPE_FR.get(r.mtype, r.mtype)} en {sens} (z médian {r.z_med:+.1f}, pic {r.z_absmax:.0f}, apparu à {r.onset * 100:.0f} % de la fenêtre)")
    return "; ".join(parts) if parts else "aucun indicateur ne dévie"


class IncidentAgent:
    def __init__(self, models: dict, index: Index, llm=None, history_filter=None, mode: str = "expliquer"):
        """mode « expliquer » (défaut) : service et type de panne viennent des modèles statistiques,
        le LLM explique, propose les actions et rédige ; mode « arbitrer » : le LLM peut choisir
        un autre candidat et un autre type (évalué : il fait moins bien, voir le rapport)."""
        assert mode in ("expliquer", "arbitrer")
        self.mode = mode
        self.m = models
        self.index = index
        self.llm = llm
        self.history_filter = history_filter    # fonction(state, doc) -> bool : exclure ce document
        self.graph = self._build()

    # ------------------------------------------------------------ nœuds
    def localiser(self, st: IncidentState) -> IncidentState:
        t = time.time()
        sf = st["sf"].copy()
        sf["score"] = self.m["ranker"].predict(sf[self.m["ranker_features"]])
        sf = sf.sort_values(["score", "service"], ascending=[False, True]).head(N_CANDIDATES)
        cands = [{"rang": i + 1, "service": r.service, "score": float(r.score),
                  "preuves": describe_service(r.service, st["mf"])} for i, r in enumerate(sf.itertuples())]
        return {"candidates": cands, "timings": {**st.get("timings", {}), "localiser": time.time() - t}}

    def qualifier(self, st: IncidentState) -> IncidentState:
        t = time.time()
        sf = add_relative_type_features(st["sf"])
        out = {}
        for c in st["candidates"][:3]:
            row = sf[sf["service"] == c["service"]]
            p = self.m["classifier"].predict_proba(row[self.m["classifier_features"]])[0]
            out[c["service"]] = dict(sorted(zip(self.m["classifier"].classes_, map(float, p)), key=lambda x: -x[1]))
        return {"fault_proba": out, "timings": {**st["timings"], "qualifier": time.time() - t}}

    def journaux(self, st: IncidentState) -> IncidentState:
        t = time.time()
        ev = log_evidence(st["logs"], st["t0"])
        keep = ev[(ev["log_score"] > 0.5) | ev["service"].isin([c["service"] for c in st["candidates"]])]
        keep = keep.sort_values("log_score", ascending=False).head(5)
        recs = [{"service": r.service, "erreurs_avant": int(r.err_before), "erreurs_apres": int(r.err_after),
                 "volume_avant": int(r.n_before), "volume_apres": int(r.n_after),
                 "nouveaux_modeles": int(r.n_new_templates), "exemples": [e[:160] for e in r.examples[:3]]}
                for r in keep.itertuples()]
        return {"log_evidence": recs, "timings": {**st["timings"], "journaux": time.time() - t}}

    def query_text(self, st: IncidentState) -> str:
        top = st["candidates"][0]
        q = f"Service {top['service']} : {top['preuves']}."
        p = st.get("fault_proba", {}).get(top["service"])
        if p:
            q = f"Panne probable : {TYPE_FR.get(next(iter(p)), '')}. " + q
        for le in st.get("log_evidence", [])[:2]:
            if le["exemples"]:
                q += f" Journaux de {le['service']} : {' | '.join(le['exemples'][:2])}."
        return q

    def rechercher(self, st: IncidentState) -> IncidentState:
        """Recherche hybride : les runbooks sont choisis par le type de panne prédit (routage
        structuré) ; les incidents passés similaires par similarité sémantique des preuves.
        (La recherche purement sémantique des runbooks échoue sur des preuves surtout chiffrées :
        voir reports/tables/retrieval_eval_summary.csv.)"""
        t = time.time()
        q = self.query_text(st)
        excl = (lambda d: self.history_filter(st, d)) if self.history_filter else None
        top = st["candidates"][0]["service"]
        types = list(st["fault_proba"].get(top, {}).keys())[:2]
        rb = []
        for ty in types:
            rid = RUNBOOK_OF[ty]
            secs = [d for d in self.index.docs if d.doc_id.startswith(rid + "#")
                    and d.meta.get("section") in ("Symptômes", "Actions immédiates")]
            rb += [(d, None) for d in secs]
        arch = [d for d in self.index.docs if d.kind == "architecture" and d.meta.get("systeme") == st["system"]][:1]
        inc = self.index.search(q, k=3, kind="incident", exclude=excl)
        retrieved = ([{"type": "runbook", "id": d.doc_id, "titre": d.title, "texte": d.text, "similarite": s} for d, s in rb]
                     + [{"type": "architecture", "id": d.doc_id, "titre": d.title, "texte": d.text, "similarite": None} for d in arch]
                     + [{"type": "incident", "id": d.doc_id, "titre": d.title, "texte": d.text, "similarite": s,
                         "service": d.meta["service"], "fault": d.meta["fault"]} for d, s in inc])
        return {"retrieved": retrieved, "timings": {**st["timings"], "rechercher": time.time() - t}}

    def build_messages(self, st: IncidentState) -> list[dict]:
        sysname = SYSTEMS[st["system"]]["name"]
        cand = "\n".join(f"{c['rang']}. {c['service']} : {c['preuves']}" for c in st["candidates"])
        fp = "\n".join(f"- {s} : " + ", ".join(f"{k} {v:.0%}" for k, v in list(p.items())[:3])
                       for s, p in st["fault_proba"].items())
        logs = "\n".join(f"- {l['service']} : erreurs {l['erreurs_avant']} -> {l['erreurs_apres']}, volume {l['volume_avant']} -> "
                         f"{l['volume_apres']}, {l['nouveaux_modeles']} nouveaux modèles ; ex. : {' | '.join(l['exemples'][:2])}"
                         for l in st.get("log_evidence", [])) or "pas de journaux disponibles"
        docs = "\n\n".join(f"[{r['id']}] {r['texte'][:600]}" for r in st["retrieved"] if r["type"] != "incident")
        incs = "\n".join(f"[{r['id']}] {r['texte'][:300]}" for r in st["retrieved"] if r["type"] == "incident") or "aucun"
        top = st["candidates"][0]["service"]
        top_type = next(iter(st["fault_proba"][top]))
        if self.mode == "arbitrer":
            task = ("Le classement des candidats est en général juste : "
                    "ne le contredis que si les journaux ou les indicateurs désignent clairement un autre candidat. "
                    "Un service dont la latence monte sans hausse de ses propres ressources est souvent une victime. "
                    "Réponds uniquement en JSON avec les clés : service (un des candidats), type_panne "
                    f"(un de {CLASSES}), confiance (0 à 1), ")
        else:
            task = (f"Les modèles statistiques désignent le service « {top} » et une panne de type « {top_type} ». "
                    "Explique ce diagnostic à partir des preuves (chiffres recopiés tels quels), signale toute preuve "
                    "qui le contredit, et propose les actions. Réponds uniquement en JSON avec les clés : "
                    f"service (« {top} »), type_panne (« {top_type} »), confiance (0 à 1), ")
        system = (
            "Tu es ingénieur SRE / AIOps. Tu analyses un incident sur une application en microservices. "
            "Les preuves viennent d'outils statistiques fiables ; ton rôle est de les confronter, pas d'inventer. "
            + task +
            "justification (2 à 3 phrases en français citant les preuves), "
            "actions (liste de 3 actions concrètes inspirées des runbooks, en français), sources (identifiants entre crochets utilisés)."
        )
        user = (f"Système : {sysname}\n\nCandidats classés par le modèle statistique :\n{cand}\n\n"
                f"Type de panne estimé par le classifieur :\n{fp}\n\nJournaux après le début de l'incident :\n{logs}\n\n"
                f"Documentation :\n{docs}\n\nIncidents passés similaires :\n{incs}\n")
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def diagnostiquer(self, st: IncidentState) -> IncidentState:
        t = time.time()
        if self.llm is None:
            return {"llm_raw": "", "diagnosis": {}, "timings": {**st["timings"], "diagnostiquer": 0.0}}
        raw = self.llm.chat(self.build_messages(st), max_tokens=450)
        return {"llm_raw": raw, "diagnosis": parse_json(raw), "timings": {**st["timings"], "diagnostiquer": time.time() - t}}

    def verifier(self, st: IncidentState) -> IncidentState:
        d = dict(st.get("diagnosis") or {})
        flags = []
        names = [c["service"] for c in st["candidates"]]
        top = names[0]
        stat_type = next(iter(st["fault_proba"][top]))
        if not d:
            if self.llm is not None:
                flags.append("réponse LLM absente ou JSON invalide : repli sur les modèles statistiques")
            d = {"service": top, "type_panne": stat_type, "confiance": None,
                 "justification": "Diagnostic des modèles statistiques seuls (mode sans LLM) : service classé premier "
                                  "et type de panne le plus probable.",
                 "actions": runbook_actions(st, stat_type), "sources": [RUNBOOK_OF[stat_type]]}
        if self.mode == "expliquer" and d.get("service") not in (None, top):
            flags.append(f"le LLM proposait « {d.get('service')} » : décision laissée au modèle statistique ({top})")
        if self.mode == "expliquer":
            d["service"], d["type_panne"] = top, stat_type
        if d.get("service") not in names:
            flags.append(f"service « {d.get('service')} » hors des candidats : remplacé par {top}")
            d["service"] = top
        if d.get("type_panne") not in CLASSES:
            p = st["fault_proba"].get(d["service"]) or st["fault_proba"][top]
            flags.append(f"type « {d.get('type_panne')} » non reconnu : remplacé par {next(iter(p))}")
            d["type_panne"] = next(iter(p))
        if not isinstance(d.get("actions"), list):
            d["actions"] = [str(d.get("actions"))] if d.get("actions") else []
        d["source_service"] = "llm" if d["service"] != top else "accord"
        return {"diagnosis": d, "guardrail": flags}

    def rapporter(self, st: IncidentState) -> IncidentState:
        d = st["diagnosis"]
        sysname = SYSTEMS[st["system"]]["name"]
        lines = [f"# Post-mortem automatique : incident {st['case']}", "",
                 f"- **Système** : {sysname}",
                 f"- **Début détecté** : t0 = {st['t0']} (horodatage Unix)",
                 f"- **Cause probable** : `{d['service']}`, {TYPE_FR.get(d['type_panne'], d['type_panne'])}"
                 + (f" (confiance {d['confiance']})" if d.get("confiance") is not None else ""), "",
                 "## Raisonnement", str(d.get("justification", "")), "",
                 "## Candidats (modèle statistique)"]
        lines += [f"{c['rang']}. `{c['service']}` : {c['preuves']}" for c in st["candidates"]]
        if st.get("log_evidence"):
            lines += ["", "## Journaux"]
            lines += [f"- `{l['service']}` : erreurs {l['erreurs_avant']} → {l['erreurs_apres']} ; "
                      f"ex. {' | '.join(l['exemples'][:2])}" for l in st["log_evidence"][:3]]
        lines += ["", "## Actions recommandées"] + [f"- {a}" for a in d.get("actions", [])]
        lines += ["", "## Sources"] + [f"- [{r['id']}] {r['titre']}" for r in st["retrieved"]]
        if st.get("guardrail"):
            lines += ["", "## Garde-fous déclenchés"] + [f"- {g}" for g in st["guardrail"]]
        return {"report": "\n".join(lines)}

    # ------------------------------------------------------------ graphe
    def _build(self):
        from langgraph.graph import END, START, StateGraph
        g = StateGraph(IncidentState)
        for name in ["localiser", "qualifier", "journaux", "rechercher", "diagnostiquer", "verifier", "rapporter"]:
            g.add_node(name, getattr(self, name))
        g.add_edge(START, "localiser")
        g.add_edge("localiser", "qualifier")
        g.add_conditional_edges("qualifier", lambda st: "journaux" if st.get("logs") is not None else "rechercher",
                                {"journaux": "journaux", "rechercher": "rechercher"})
        g.add_edge("journaux", "rechercher")
        g.add_edge("rechercher", "diagnostiquer")
        g.add_edge("diagnostiquer", "verifier")
        g.add_edge("verifier", "rapporter")
        g.add_edge("rapporter", END)
        return g.compile()

    def run(self, case: str, system: str, t0: int, sf: pd.DataFrame, mf: pd.DataFrame, logs=None) -> IncidentState:
        return self.graph.invoke({"case": case, "system": system, "t0": t0, "sf": sf, "mf": mf, "logs": logs, "timings": {}})


def runbook_actions(st: IncidentState, fault_type: str, n: int = 3) -> list[str]:
    """Actions immédiates du runbook du type de panne (mode sans LLM)."""
    for r in st.get("retrieved", []):
        if r["id"].startswith(RUNBOOK_OF[fault_type] + "#") and "Actions immédiates" in r["titre"]:
            return [l.lstrip("- ").strip() for l in r["texte"].splitlines() if l.startswith("- ")][:n]
    return []


def incident_evidence_text(svc: str, mf_case: pd.DataFrame, logs_ev: pd.DataFrame | None) -> str:
    txt = describe_service(svc, mf_case)
    if logs_ev is not None and len(logs_ev):
        row = logs_ev[logs_ev["service"] == svc]
        if len(row) and row.iloc[0]["examples"] is not None and len(row.iloc[0]["examples"]):
            txt += " ; journaux : " + " | ".join(list(row.iloc[0]["examples"])[:2])
    return txt

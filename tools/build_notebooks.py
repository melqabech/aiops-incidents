"""Construit les notebooks de présentation à partir des artefacts du pipeline (tables, figures, results.json).

    python tools/build_notebooks.py
    jupyter nbconvert --execute --inplace notebooks/*.ipynb
"""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "notebooks"
NB.mkdir(exist_ok=True)

SETUP = """import json
from pathlib import Path
import pandas as pd
from IPython.display import Image, Markdown, display
pd.set_option("display.width", 200); pd.set_option("display.max_columns", 40)
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
T, F = ROOT / "reports" / "tables", ROOT / "reports" / "figures"
R = json.loads((ROOT / "reports" / "results.json").read_text())
def tab(name, **kw): return pd.read_csv(T / f"{name}.csv", **kw)
def fig(name): display(Image(filename=str(F / name)))"""


def build(name, cells):
    nb = nbf.v4.new_notebook()
    nb.cells = [nbf.v4.new_code_cell(SETUP)]
    for kind, src in cells:
        nb.cells.append(nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(src))
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nbf.write(nb, NB / name)


md = lambda s: ("md", s)
code = lambda s: ("code", s)

build("01_donnees_et_detection.ipynb", [
    md("# 1. Données RCAEval et détection des incidents\n\n"
       "RCAEval (WWW 2025) rassemble **735 pannes réelles injectées** dans trois applications en microservices "
       "(Online Boutique, Sock Shop, Train Ticket). Chaque cas contient une seconde de métriques par conteneur "
       "(CPU, mémoire, latence, charge, erreurs, sockets, disque), parfois les journaux applicatifs, et la vérité : "
       "le service fautif, le type de panne et l'instant d'injection.\n\n"
       "- **RE1** : 375 cas, métriques seules, 5 types (CPU, mémoire, disque, délai réseau, perte de paquets) ;\n"
       "- **RE2** : 270 cas, métriques + journaux, 6 types (+ épuisement des sockets) ;\n"
       "- **RE3** : 90 cas, **fautes dans le code** (paramètre faux, appel manquant, exception non gérée...)."),
    code('tab("data_overview")'),
    code('R["data"]'),
    code('fig("01_exemple_incident.png")'),
    md("## Détecter sans connaître l'instant de la panne\n\n"
       "Le benchmark donne l'instant d'injection aux méthodes de localisation. En exploitation, il faut d'abord "
       "**détecter**. Score par seconde : z-score robuste glissant de chaque indicateur (référence = 120 s précédentes), "
       "divisé par le **bruit normal de cet indicateur appris sur les autres incidents du même système**, puis moyenne "
       "des 3 indicateurs les plus déviants. Seuil réglé pour 10 % de cas avec fausse alerte avant la panne."),
    code('tab("detection_by_system")'),
    code('tab("detection_by_fault")'),
    code('fig("05_detection.png")'),
    md("**Lecture.** Sur Online Boutique et Sock Shop, 59 à 74 % des pannes sont détectées en moins de 5 minutes "
       "(délai médian ≈ 25 s) pour 10 % de fausses alertes ; sur Train Ticket (≈ 370 indicateurs), seulement 26 %. "
       "Les pannes de code et de mémoire se voient le mieux, les pannes CPU le moins bien (stress modéré). "
       "Sans la normalisation par le bruit appris, la détection tombait à 35 % (OB, SS) et 18 % (TT). "
       "C'est le maillon le plus faible du projet : on mesure donc aussi (notebook 2) ce que coûte une alerte "
       "en avance ou en retard pour la localisation."),
])

build("02_cause_racine.ipynb", [
    md("# 2. Localiser le service fautif\n\n"
       "**Protocole RCAEval** : 10 minutes avant et après le début de la panne ; AC@k = part des cas où le vrai service "
       "est dans les k premiers ; Avg@5 = moyenne de AC@1 à AC@5. Notre modèle est toujours évalué sur un **système "
       "jamais vu** : entraîné sur deux applications, testé sur la troisième."),
    md("## Méthodes comparées\n"
       "- références RCAEval (implémentation officielle 1.12.3) : BARO (FSE 2024), N-sigma, ε-Diagnosis, PC + PageRank, "
       "CIRCA, Granger + PageRank (les méthodes à graphe causal sont lancées seulement là où elles tiennent sur 4 CPU) ;\n"
       "- **règle « déviation médiane »** : le service dont un indicateur s'est déplacé le plus durablement ;\n"
       "- **classement appris** : chaque service est décrit par la forme de sa déviation (ampleur, persistance, "
       "moment d'apparition, type d'indicateur, valeurs relatives au reste du système) ; LightGBM LambdaRank apprend "
       "à classer les services, un incident = un groupe."),
    code('b = tab("rca_benchmark_by_suite"); b[["methode", "suite", "n", "couverture", "AC@1", "AC@3", "Avg@5", "Avg@5_ic_bas", "Avg@5_ic_haut", "AC@1_indicateur"]]'),
    code('fig("02_rca_benchmark.png")'),
    md("## Tests appariés (mêmes incidents)\nMcNemar exact sur AC@1, bootstrap apparié (2 000 tirages) sur Avg@5."),
    code('tab("rca_paired_tests")'),
    code('tab("rca_benchmark_by_dataset").pivot(index="dataset", columns="method", values="AC@1").round(3)'),
    code('fig("03_rca_by_fault.png")'),
    md("**Pourquoi BARO s'effondre sur RE2 et RE3.** BARO classe les indicateurs par leur z-score robuste *maximal*. "
       "Un indicateur presque constant en temps normal (le disque de la base de sessions de Sock Shop, celui de redis "
       "dans Online Boutique) a un écart interquartile proche de zéro : le moindre à-coup donne un z énorme. "
       "Cet indicateur prend la première place dans 81 des 90 incidents RE2-SS et dans les 30 incidents RE3-OB. "
       "La déviation *médiane* et les variables relatives du classement appris corrigent ce biais."),
    md("## Robustesse"),
    code('tab("rca_seed_stability").groupby("suite")[["AC@1", "Avg@5"]].agg(["mean", "std"]).round(3)'),
    code('tab("rca_transfer_re1_to_new_faults")'),
    md("Entraîné **seulement sur RE1** (5 types de pannes, métriques seules) des deux autres systèmes, le modèle "
       "garde 81 % de AC@1 sur RE2 et 78 % sur RE3 du troisième système : il généralise à des pannes qu'il n'a jamais "
       "vues (sockets, fautes de code)."),
    code('tab("rca_vs_detection_delay").pivot(index="delta_s", columns="method", values="AC@1")'),
    code('fig("06_rca_vs_delay.png")'),
    code('fig("04_rca_feature_importance.png")'),
    md("**Limites.** Les pannes réseau (délai, perte) restent les plus difficiles (AC@1 ≈ 55 à 66 %) : leur seul symptôme "
       "est la latence, qui se propage aux appelants. Train Ticket (≈ 40 services) est le système le plus dur. "
       "Les incidents sont des pannes injectées, une à la fois : une vraie production cumule changements, "
       "pannes multiples et télémétrie incomplète."),
])

build("03_type_de_panne_et_recherche.ipynb", [
    md("# 3. Qualifier la panne et retrouver la bonne procédure\n\n"
       "Une fois le service trouvé, l'équipe d'exploitation doit savoir **quoi faire**. Deux briques : un classifieur "
       "du type de panne (à partir de la signature du service) et une recherche documentaire (RAG) dans les runbooks "
       "et l'historique des incidents."),
    code('R["fault_type"]'),
    code('fig("07_fault_type_confusion.png")'),
    md("Les confusions sont physiques, pas statistiques : **CPU ↔ disque** (RE1 n'a pas d'indicateur disque, un stress "
       "disque se voit comme du CPU) et **délai ↔ perte** (les deux ne se voient qu'à travers la latence). "
       "En 5 familles, 81 % de bonnes réponses."),
    md("## Recherche documentaire : sémantique seule ou hybride ?\n"
       "Embeddings multilingues (paraphrase-multilingual-MiniLM, ONNX sur CPU). Trois requêtes comparées : "
       "preuves brutes, preuves en français, preuves + type de panne prédit. L'historique d'un incident ne contient "
       "que des incidents du même système **sans la même panne** (même service et même type exclus)."),
    code('tab("retrieval_eval_summary")'),
    md("**Lecture.** Sur des preuves surtout chiffrées, la recherche sémantique seule retrouve le bon runbook dans "
       "24 % des cas seulement. Ajouter le type prédit (recherche hybride) monte à 32 % et à 57 % pour la bonne "
       "famille. D'où le choix de l'agent : **router vers le runbook par le type prédit** (structuré, 59 % / 81 %) "
       "et réserver la similarité sémantique aux incidents passés."),
])

build("04_agent_llm.ipynb", [
    md("# 4. Agent d'analyse d'incident (LangGraph + RAG + LLM open source local)\n\n"
       "Graphe : localiser → qualifier → journaux → rechercher → diagnostiquer (LLM) → vérifier (garde-fous) → rapporter.\n\n"
       "Le LLM (Qwen 2.5 3B Instruct, GGUF 4 bits, llama.cpp sur CPU) ne remplace pas les modèles statistiques : "
       "deux modes sont comparés. **Arbitrer** : il confronte leurs sorties aux journaux et à la documentation et peut changer "
       "de service ou de type. **Expliquer** (retenu) : service et type viennent des modèles, le LLM justifie et rédige le post-mortem. "
       "Garde-fous : réponse JSON, service parmi les 5 candidats, type de panne dans la liste ; sinon repli statistique. "
       "Aucune donnée ne sort de la machine."),
    code('tab("agent_eval_summary")'),
    code('fig("08_agent_vs_statistique.png")'),
    code('c = tab("agent_eval_cases"); c[c.changed_service][["case", "true_service", "ranker_top1", "agent_service", "agent_ok"]]'),
    md("## Mode « arbitrer » : le petit LLM dégrade la décision\n"
       "Il change le service dans environ 1 cas sur 6 et n'a raison qu'une fois sur cinq : un modèle généraliste de 3 milliards "
       "de paramètres ne lit pas mieux des preuves chiffrées qu'un classement appris sur 735 incidents."),
    md("## Mode « expliquer » (retenu)\nLe LLM ne décide plus ; on mesure ce qui reste de son ressort : JSON valide, "
       "chiffres cités présents dans les preuves (fidélité), désaccord exprimé, temps de réponse sur CPU."),
    code('tab("agent_explain_summary")'),
    code('p = sorted((ROOT / "reports" / "agent" / "postmortems").glob("*.md"))[0]; display(Markdown(p.read_text()))'),
])
print("ok")

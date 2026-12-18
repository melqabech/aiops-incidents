# AIOps : détecter, localiser et expliquer les pannes d'une application en microservices

Projet de portfolio IA / data pour l'exploitation (« AIOps »). Quand une application faite de dizaines de microservices tombe en panne, la chaîne répond à trois questions : **quand** l'incident a commencé, **quel service** en est la cause et **de quelle panne** il s'agit, puis **que faire** (procédure et post-mortem rédigés par un agent LLM open source qui tourne en local).

Tout est mesuré sur **RCAEval** (WWW 2025), un benchmark public de **735 pannes réelles injectées** dans trois applications (Online Boutique, Sock Shop, Train Ticket), avec une règle stricte : **un modèle n'est jamais testé sur l'application qui a servi à l'entraîner**.

![Localisation du service fautif](reports/figures/02_rca_benchmark.png)

## Résultats clés

| Brique | Résultat (application jamais vue) |
|---|---|
| **Cause racine** : bon service en 1re position (AC@1) | **84 % (RE1), 86 % (RE2), 97 % (RE3)** contre 72 %, 29 % et 26 % pour BARO (FSE 2024), 64 %, 80 %, 73 % pour N-sigma ; sur les 2 petits systèmes, 91–98 % contre 66–75 % pour CIRCA (graphe causal) |
| Transfert à des pannes jamais vues (entraîné sur RE1 seul) | 81 % (RE2 : sockets), 78 % (RE3 : fautes de code) |
| Alerte décalée de −30 s à +60 s | AC@1 reste entre 83 et 86 % |
| **Type de panne** | 59 % sur 7 types, **81 % sur 5 familles** |
| **Détection** sans connaître l'instant (10 % de fausses alertes) | 59 % (Online Boutique), 74 % (Sock Shop), 26 % (Train Ticket) en moins de 5 min, délai médian ≈ 25 s |
| **Recherche documentaire** (RAG) | hybride (preuves + type prédit) : bonne famille de runbook 57 % contre 41 % en sémantique seule |
| **Agent LLM local** (Qwen 2.5 3B, CPU) | post-mortem en ≈ 70 s, JSON valide 100 %, chiffres fidèles aux preuves 93 % ; comme juge, il dégrade la décision (83 % contre 88 %) : il explique, les modèles décident |

## Ce que le projet fait de différent

- **Une seule statistique ne suffit pas.** BARO classe les indicateurs par leur z-score maximal : un indicateur presque constant (disque d'une base de sessions) prend la première place dans 81 des 90 incidents RE2-SS. On décrit plutôt chaque service par la *forme* de sa déviation (ampleur, persistance, **moment d'apparition** car une cause précède ses effets, type d'indicateur, valeurs relatives au système) et on **apprend à classer** les services (LightGBM LambdaRank).
- **Évaluation honnête** : application jamais vue, tests appariés (McNemar, bootstrap), 5 graines, transfert vers des pannes absentes de l'entraînement, sensibilité à une détection en avance ou en retard ; variables « identité du service » exclues (seules, elles font jeu égal avec le hasard).
- **Détection** avec un bruit normal appris par indicateur sur l'historique du système : 2 fois plus de pannes détectées au même taux de fausses alertes.
- **RAG mesuré, pas supposé** : la recherche sémantique seule se trompe souvent de procédure sur des preuves chiffrées ; l'agent route donc vers le runbook par le type prédit et réserve la similarité aux incidents passés.
- **LLM open source local** (Qwen 2.5 via llama.cpp) : aucune donnée d'incident ne sort de la machine, une contrainte réelle chez un opérateur. Le LLM est encadré par des **garde-fous** (JSON, service parmi les candidats, type autorisé, sinon repli statistique).

## Architecture

```
métriques (1/s) ──► détection (z robuste / bruit appris) ──► t0
                                   │
                                   ▼
                 signature par service (ampleur, persistance, apparition, type)
                                   │
              ┌────────────────────┼────────────────────┐
              ▼                    ▼                    ▼
   classement LambdaRank   type de panne (LightGBM)   journaux : modèles nouveaux / d'erreur
              └──────────── agent LangGraph ────────────┘
                 rechercher (runbook par type + incidents similaires, embeddings)
                 diagnostiquer (Qwen 2.5 local) → vérifier (garde-fous) → post-mortem Markdown
                                   │
                         API FastAPI · Streamlit · Docker · CI
```

## Agent (LangGraph + RAG + LLM local)

Graphe LangGraph de 7 étapes : **localiser** (classement des services) → **qualifier** (type de panne) → **journaux** (modèles de logs nouveaux ou d'erreur après l'incident, si disponibles) → **rechercher** (runbook choisi par le type prédit + incidents passés semblables par embeddings, en excluant toute panne identique) → **diagnostiquer** (Qwen 2.5 3B, llama.cpp, CPU, sortie JSON) → **vérifier** (garde-fous) → **rapporter** (post-mortem Markdown). Le LLM est interchangeable : local (llama.cpp), Ollama sur un poste, ou Gemini avec une clé en variable d'environnement ; sans LLM, l'agent produit quand même un rapport à partir des runbooks.

Deux modes ont été mesurés sur des incidents de systèmes jamais vus :

| Mode | Ce que fait le LLM | Résultat |
|---|---|---|
| « arbitrer » (60 incidents) | peut changer le service et le type proposés | bon service 83 % contre **88 %** pour le modèle statistique seul ; il change le service dans 17 % des cas et n'a raison que 1 fois sur 5 |
| **« expliquer »** (retenu, 20 incidents) | rédige le diagnostic et les actions ; service et type viennent des modèles | JSON valide 100 %, **chiffres cités fidèles aux preuves 93 %**, bon service 95 %, ≈ 67 s par incident sur 4 CPU |

Conclusion assumée : un petit LLM local n'apporte rien comme juge, il dégrade la décision. Il est utile pour **rédiger** un diagnostic lisible et un post-mortem à partir des preuves, sous garde-fous. Exemples : [reports/agent/postmortems/](reports/agent/postmortems/).

![Agent vs modèles statistiques](reports/figures/08_agent_vs_statistique.png)

## Structure

```
aiops_incidents/
├── src/
│   ├── data.py          # lecture RCAEval (Parquet), prétraitement identique au protocole officiel
│   ├── features.py      # signature d'un incident : indicateurs puis services
│   ├── detection.py     # score d'anomalie en ligne, bruit normal appris, seuil
│   ├── baselines.py     # BARO, N-sigma, ε-Diagnosis, CIRCA, PC, Granger (RCAEval)
│   ├── rca.py           # classement LambdaRank des services
│   ├── fault_type.py    # type de panne
│   ├── logs.py          # modèles de journaux, preuves avant / après
│   ├── kb.py            # base de connaissances, embeddings, recherche
│   ├── llm.py           # llama.cpp (local), Ollama, Gemini : interface commune
│   ├── agent.py         # graphe LangGraph, garde-fous, post-mortem
│   └── service.py       # couche commune API / tableau de bord
├── knowledge_base/      # 7 runbooks + 3 fiches d'architecture (Markdown)
├── run_pipeline.py      # audit, références, détection, cause racine, type, modèles finaux
├── tools/               # signatures, scores, évaluation de l'agent, notebooks
├── api/main.py          # FastAPI
├── dashboard/app.py     # Streamlit
├── notebooks/           # 01 → 04, exécutés
├── reports/             # rapport, figures, tables, results.json, post-mortems générés
├── tests/               # pytest (sans données ni LLM)
├── Dockerfile, .github/workflows/ci.yml
└── models/              # modèles entraînés (joblib) ; LLM et embeddings téléchargés à part
```

## Reproduire

```bash
pip install -r requirements.txt
python scripts/download_data.py --llm      # RCAEval Parquet (≈ 0,7 Go) + Qwen 2.5 3B GGUF (≈ 2 Go)
python tools/build_features.py && python tools/build_scores.py
python tools/run_baselines.py               # références RCAEval (≈ 45 min sur 4 CPU, mises en cache)
python run_pipeline.py                      # ≈ 10 min
python tools/eval_agent.py --retrieval --llm models/llm/qwen2.5-3b-instruct-q4_k_m.gguf --n 60
python tools/summarize_agent.py
python tools/eval_agent.py --llm models/llm/qwen2.5-3b-instruct-q4_k_m.gguf --mode expliquer --n 20
python tools/summarize_agent.py reports/agent/agent_explain_qwen2.5-3b-instruct-q4_k_m.jsonl
python -m pytest -q tests
uvicorn api.main:app --reload               # POST /analyze {"case": "re2ob_checkoutservice_mem_1"}
streamlit run dashboard/app.py
```

Avec Ollama sur le poste : `OLLAMA_MODEL=qwen2.5:3b uvicorn api.main:app`.

### Lancer avec Docker
```bash
docker build -t aiops-incidents .
docker run -p 8000:8000 -v $PWD/data:/app/data -v $PWD/models:/app/models aiops-incidents
curl localhost:8000/health
curl -X POST localhost:8000/analyze -H 'content-type: application/json' \
     -d '{"case": "re2ss_payment_mem_2", "use_llm": true}'   # ≈ 1 min sur 4 CPU avec le LLM
```
Image testée : `/health`, `/cases`, `/analyze` sans LLM (≈ 15 s) et avec Qwen 2.5 3B (≈ 1 min).

## Limites

Pannes injectées une à une dans des applications de démonstration ; détection encore faible sur le grand système ; LLM de petite taille sur CPU ; références à graphe causal lancées seulement sur les deux petits systèmes. Aucune donnée d'entreprise : le projet illustre une méthode. Détails dans [reports/rapport_aiops.md](reports/rapport_aiops.md).

## Sources
- Pham, Zhang, Ha, Salim, Zhang. *RCAEval: A Benchmark for Root Cause Analysis of Microservice Systems with Telemetry Data*, WWW 2025 Companion. [arXiv:2412.17015](https://arxiv.org/abs/2412.17015) · données : [Hugging Face](https://huggingface.co/datasets/phamquiluan/RCAEval) (licence MIT).
- Pham, Ha, Zhang. *BARO: Robust Root Cause Analysis for Microservices via Multivariate Bayesian Online Change Point Detection*, FSE 2024.
- Qwen 2.5 Instruct (Alibaba, licence Qwen / Apache 2.0 selon la taille) ; llama.cpp ; LangGraph ; fastembed.

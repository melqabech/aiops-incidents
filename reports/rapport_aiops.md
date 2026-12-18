# AIOps : détecter, localiser et expliquer les pannes d'une application en microservices

*Projet personnel. Données publiques RCAEval (WWW 2025). Tout tourne sur CPU, sans API externe.*

## 1. Le problème

Une application moderne est faite de dizaines de services qui s'appellent les uns les autres. Quand l'un d'eux tombe en panne, l'alerte arrive souvent sur un autre (le frontend devient lent) et des centaines d'indicateurs bougent en même temps. L'équipe d'exploitation doit répondre vite à trois questions :

1. **Quand** l'incident a-t-il commencé ? (détection)
2. **Quel service** en est la cause, et **quelle panne** ? (analyse de cause racine)
3. **Que faire**, et comment le documenter ? (procédure, post-mortem)

Le projet construit une chaîne qui répond aux trois, mesurée sur un benchmark public où la vérité est connue.

## 2. Données

[RCAEval](https://arxiv.org/abs/2412.17015) (Pham et al., WWW 2025) : **735 pannes injectées** dans trois applications de démonstration déployées sur Kubernetes, avec une mesure par seconde de chaque indicateur.

| Suite | Cas | Contenu | Pannes |
|---|---|---|---|
| RE1 | 375 | métriques | CPU, mémoire, disque, délai réseau, perte de paquets |
| RE2 | 270 | métriques + journaux | les mêmes + épuisement des sockets |
| RE3 | 90 | métriques + journaux | fautes dans le code (paramètre faux ou manquant, appel manquant, mauvaise valeur de retour, exception non gérée) |

Systèmes : Online Boutique (11 services), Sock Shop (≈ 10 services et leurs bases), Train Ticket (≈ 40 services, jusqu'à 376 indicateurs). Copie Parquet de Hugging Face (`phamquiluan/RCAEval`), traces non utilisées.

**Règle d'évaluation, appliquée partout** : un modèle appris n'est jamais testé sur l'application qui a servi à l'entraîner (entraînement sur deux systèmes, test sur le troisième). C'est la situation d'un outil livré à un nouveau client.

## 3. Détection

Le benchmark fournit l'instant de la panne aux méthodes de localisation ; en exploitation, il faut le trouver. Score par seconde : z-score robuste glissant de chaque indicateur (médiane et écart interquartile des 120 s précédentes), **divisé par le bruit normal de cet indicateur appris sur les autres incidents du même système**, puis moyenne des 3 indicateurs les plus déviants. Le seuil est réglé sur l'historique du système (autres pannes) pour que 10 % des périodes normales déclenchent une fausse alerte.

| Système | Détectées en moins de 5 min | Délai médian | Fausses alertes (cas) |
|---|---|---|---|
| Online Boutique | 59 % | 23 s | 10 % |
| Sock Shop | 74 % | 25 s | 11 % |
| Train Ticket | 26 % | 39 s | 11 % |

La normalisation par le bruit appris est décisive : sans elle, 35 %, 36 % et 18 %. Les fautes de code (50 à 100 %) et les fuites mémoire (65 %) se détectent le mieux, les stress CPU le moins bien (33 %). **C'est le maillon le plus faible** : avec 6 à 12 minutes de fonctionnement normal par incident, on ne peut pas apprendre un vrai modèle de saisonnalité.

## 4. Localiser le service fautif

### Méthode
Les méthodes de référence classent les indicateurs avec une seule statistique (BARO, FSE 2024 : le z-score robuste maximal après l'incident). Ici, chaque **service** est décrit par la forme de sa déviation :

- ampleur (z robuste maximal, médian, 90ᵉ centile, statistique de Kolmogorov-Smirnov) et persistance (part des secondes anormales) ;
- **moment d'apparition** : une cause précède ses effets, le service fautif dévie en général avant ceux qui l'appellent ;
- type d'indicateur touché (CPU, mémoire, latence, sockets, disque, erreurs) et sens du changement ;
- **valeurs relatives** au reste du système (rapport au maximum, rang) : c'est ce qui rend le modèle transférable d'une application à l'autre.

Un modèle LightGBM **LambdaRank** (apprentissage de classement, un incident = un groupe) apprend à ordonner les services. Les variables qui décrivent le service plutôt que l'incident (nombre d'indicateurs, bruit habituel) sont exclues : seules, elles ne font pas mieux que le hasard, preuve que le modèle n'apprend pas « quels services le benchmark a choisi de casser ».

### Résultats (AC@1 = bon service en première position)

| Méthode | RE1 | RE2 | RE3 |
|---|---|---|---|
| Hasard | 9 % | 9 % | 7 % |
| ε-Diagnosis | 6 % | 6 % | 2 % |
| PC + PageRank (OB, SS seulement) | 14 % | 16 % | 10 % |
| Granger + PageRank (OB, SS seulement) | 15 % | 13 % | 23 % |
| CIRCA (OB, SS seulement) | 66 % | 69 % | 75 % |
| N-sigma | 64 % | 80 % | 73 % |
| BARO (FSE 2024) | 72 % | 29 % | 26 % |
| Règle « déviation médiane » | 78 % | 73 % | 57 % |
| **Classement appris (système jamais vu)** | **84 %** | **86 %** | **97 %** |

Avg@5 : 0,92 / 0,93 / 0,99. Références lancées avec l'implémentation officielle RCAEval 1.12.3 sur la même fenêtre (10 min avant et après). Les références à graphe causal ont été lancées sur Online Boutique et Sock Shop (sur Train Ticket, 200 à 360 indicateurs par incident, le calcul est trop long sur 4 CPU). Sur ces mêmes incidents, le classement appris atteint 91 % / 92 % / 98 % contre 66 % / 69 % / 75 % pour CIRCA, la meilleure d'entre elles. Gains significatifs face à BARO, N-sigma et CIRCA sur les trois suites (McNemar exact, p < 0,03 ; bootstrap apparié de Avg@5 entièrement positif). Écart-type sur 5 graines : < 1 point.

**Pourquoi BARO s'effondre sur RE2 et RE3** : un indicateur presque constant en temps normal (disque de la base de sessions de Sock Shop, disque de redis dans Online Boutique) a un écart interquartile quasi nul ; le moindre à-coup lui donne un z-score énorme. Il prend la première place dans 81 des 90 incidents RE2-SS et dans les 30 incidents RE3-OB. Le maximum est une statistique fragile ; la médiane et les comparaisons relatives ne le sont pas.

**Robustesse**
- Entraîné **seulement sur RE1** des deux autres systèmes (5 pannes, pas de sockets ni de code), le modèle garde 81 % (RE2) et 78 % (RE3) sur le troisième.
- Alerte en avance ou en retard : AC@1 de 86 % à l'instant exact, 85 % à +60 s, 83 % à −30 s, 77 % à −60 s, 80 % à +120 s. Le modèle reste au-dessus de la règle et de BARO quelle que soit l'erreur.
- Points faibles : pannes réseau (délai 66 %, perte 55 %), dont le seul symptôme est une latence qui se propage aux appelants ; Train Ticket (70 % en RE1).

## 5. Qualifier la panne

Classifieur LightGBM sur la signature du service suspect (part de chaque type d'indicateur dans la déviation, sens, moment d'apparition). Sur un système jamais vu : **59 % sur 7 types, 81 % sur 5 familles**. Les confusions sont physiques : CPU ↔ disque (RE1 n'exporte pas d'indicateur disque, un stress disque se voit comme du CPU) et délai ↔ perte (les deux ne se voient qu'à travers la latence). Il faudrait des indicateurs réseau (retransmissions TCP) pour les séparer.

## 6. Retrouver la procédure (RAG)

Base de connaissances : 7 runbooks (un par type de panne : symptômes, vérifications, actions immédiates, actions de fond), 3 fiches d'architecture et l'historique des incidents résolus (735 fiches : service, panne, indicateurs qui ont bougé, extraits de journaux). Embeddings multilingues (`paraphrase-multilingual-MiniLM-L12-v2`, ONNX via fastembed, CPU). L'historique consulté pour un incident exclut toute panne identique (même service, même type) : on ne retrouve jamais « la réponse ».

| Requête | Bon runbook en 1er | Bonne famille en 1er | Incident de même famille dans les 3 premiers |
|---|---|---|---|
| preuves brutes | 24 % | 41 % | 52 % |
| preuves en français | 23 % | 44 % | 50 % |
| **hybride : preuves + type prédit** | **32 %** | **57 %** | **69 %** |

Sur des preuves surtout chiffrées, la recherche purement sémantique se trompe souvent de procédure. D'où le choix retenu dans l'agent : **router vers le runbook par le type prédit** (structuré) et réserver la similarité sémantique aux incidents passés.

## 7. Agent d'analyse d'incident

**Graphe LangGraph (7 nœuds)** : localiser → qualifier → journaux (seulement si l'incident a des logs) → rechercher → diagnostiquer → vérifier → rapporter.

- *Journaux* : chaque ligne est réduite à un modèle (nombres, identifiants, adresses masqués) ; on compare les modèles avant et après le début de l'incident et on garde les modèles nouveaux ou d'erreur du service suspect.
- *Rechercher* : runbook choisi par le type prédit (section 6) et 3 incidents passés semblables par embeddings, même système, sans aucune panne identique (même service et même type).
- *Diagnostiquer* : Qwen 2.5 3B Instruct (GGUF Q4_K_M, llama.cpp, température 0, sortie JSON imposée). Interface commune avec Ollama et Gemini (clé lue dans `GEMINI_API_KEY`, jamais dans le code).
- *Vérifier* : JSON valide, service parmi les candidats, type parmi les 7 autorisés ; sinon repli sur le modèle statistique. On mesure aussi la **fidélité des chiffres** : part des nombres cités par le LLM qui figurent dans les preuves fournies.

**Mode « arbitrer »** (le LLM peut changer de service ou de type), 60 incidents tirés au hasard (46 RE2, 14 RE3) :

| | Modèles statistiques | Agent |
|---|---|---|
| Bon service en 1re réponse | **88 %** | 83 % |
| Bon type (7 classes) | **58 %** | 50 % |
| Bonne famille de panne | **72 %** | 62 % |
| Service et type justes | **50 %** | 38 % |

Le LLM change le service dans 17 % des cas et n'a raison qu'une fois sur cinq. JSON valide 100 %, garde-fous jamais déclenchés, chiffres fidèles 96 %, ≈ 63 s par incident (médiane, 4 CPU). Un petit modèle généraliste ne lit pas mieux les preuves chiffrées qu'un classement appris sur 735 incidents.

**Mode « expliquer »** (retenu par défaut) : service et type sont imposés par les modèles statistiques ; le LLM rédige la justification, les vérifications et les actions, et peut signaler un désaccord. Sur 20 incidents : JSON valide 100 %, chiffres fidèles 93 %, aucun désaccord exprimé, bon service 95 %, ≈ 67 s de LLM par incident.

Conclusion : le LLM sert à **expliquer et documenter** (post-mortem prêt à relire), pas à décider. Avec un modèle plus grand (API), le mode « arbitrer » serait à réévaluer avec le même protocole. Échantillons petits (60 et 20 incidents) : ordres de grandeur, pas des écarts fins.

## 8. Industrialisation

- `api/main.py` : API FastAPI (`/analyze` pour un incident du benchmark, `/analyze/raw` pour des métriques envoyées en JSON).
- `dashboard/app.py` : tableau de bord Streamlit (résultats, analyse d'un incident, post-mortems).
- `Dockerfile`, `.github/workflows/ci.yml` : image de l'API, tests automatiques (pytest) et construction de l'image à chaque modification.
- `tests/test_pipeline.py` : 8 tests sans données ni LLM (métriques, signature, détection, journaux, recherche, graphe de l'agent avec un faux LLM et ses garde-fous).

## 9. Limites

- **Pannes injectées**, une à la fois, sur des applications de démonstration : pas de changements de configuration, pas de pannes multiples, pas de télémétrie manquante.
- **Détection** encore faible sur le grand système (Train Ticket) ; peu d'historique normal par incident.
- Le LLM est petit (3 milliards de paramètres, CPU) : il reste derrière les modèles statistiques et doit être encadré par des garde-fous.
- Références à graphe causal (PC, Granger, CIRCA) lancées seulement sur les deux petits systèmes (Online Boutique, Sock Shop), faute de temps de calcul sur 4 CPU pour Train Ticket.
- Aucune donnée d'Orange ou de Sofrecom : le projet illustre une méthode, pas une production réelle.

## 10. Reproduire

```bash
pip install -r requirements.txt
python scripts/download_data.py --llm          # RCAEval (≈ 0,7 Go) + Qwen 2.5 3B (≈ 2 Go)
python tools/build_features.py && python tools/build_scores.py
python run_pipeline.py                          # références, détection, cause racine, type, modèles finaux
python tools/eval_agent.py --retrieval --llm models/llm/qwen2.5-3b-instruct-q4_k_m.gguf --n 60
python tools/summarize_agent.py
python tools/eval_agent.py --llm models/llm/qwen2.5-3b-instruct-q4_k_m.gguf --mode expliquer --n 20
python tools/summarize_agent.py reports/agent/agent_explain_qwen2.5-3b-instruct-q4_k_m.jsonl
```

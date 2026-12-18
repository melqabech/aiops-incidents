"""Chemins et paramètres communs du projet AIOps."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "rcaeval"          # copie Parquet de RCAEval (Hugging Face)
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"
FIG_DIR = REPORTS_DIR / "figures"
TABLE_DIR = REPORTS_DIR / "tables"
MODELS_DIR = ROOT / "models"
KB_DIR = ROOT / "knowledge_base"

HF_REPO = "phamquiluan/RCAEval"

# Protocole RCAEval (main.py, --length 20) : 10 minutes avant et 10 minutes après l'injection,
# une observation par seconde.
WINDOW_S = 600

SEED = 42

# Systèmes : nom lisible et service d'entrée (celui que voit l'utilisateur final)
SYSTEMS = {
    "ob": {"name": "Online Boutique", "entry": "frontend"},
    "ss": {"name": "Sock Shop", "entry": "front-end"},
    "tt": {"name": "Train Ticket", "entry": "ts-ui-dashboard"},
}

# Familles d'indicateurs présentes dans les colonnes « <service>_<indicateur> »
METRIC_TYPES = ["cpu", "mem", "socket", "diskio", "workload", "latency", "error"]

FAULT_LABELS_FR = {
    "cpu": "saturation CPU",
    "mem": "fuite / saturation mémoire",
    "disk": "saturation des entrées-sorties disque",
    "delay": "latence réseau",
    "loss": "perte de paquets réseau",
    "socket": "épuisement des sockets",
    "f1": "faute de code F1",
    "f2": "faute de code F2",
    "f3": "faute de code F3",
    "f4": "faute de code F4",
    "f5": "faute de code F5",
}

for _d in (PROCESSED_DIR, FIG_DIR, TABLE_DIR, MODELS_DIR, KB_DIR):
    _d.mkdir(parents=True, exist_ok=True)

"""Lance les méthodes de référence RCAEval sur tous les cas (cache incrémental)."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import case_index
from src.baselines import BASELINES, run_baseline

methods = sys.argv[1:] or list(BASELINES)
idx = case_index()
for m in methods:
    st = time.time()
    res = run_baseline(m, idx)
    print(m, len(res), "cas", round(time.time() - st), "s", flush=True)

"""Score d'anomalie seconde par seconde pour chaque cas (détection sans connaître t0).

1. bruit normal de chaque indicateur dans chaque cas (période avant la panne) ;
2. score de chaque cas, en normalisant chaque indicateur par la médiane de son bruit normal
   dans les *autres* incidents du même système (hors répétitions de la même panne) :
   on n'utilise jamais la période normale du cas évalué pour se calibrer.
"""
import sys, warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from src.config import PROCESSED_DIR
from src.data import case_index, read_metrics
from src.detection import anomaly_score, normal_noise


def noise_one(a):
    warnings.filterwarnings("ignore")
    case, t0 = a
    n = normal_noise(read_metrics(case), t0)
    return pd.DataFrame({"case": case, "metric": n.index, "noise": n.values})


def score_one(a):
    warnings.filterwarnings("ignore")
    case, noise = a
    s = anomaly_score(read_metrics(case), noise); s["case"] = case
    return s


if __name__ == "__main__":
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    idx = case_index()
    idx["group"] = idx["case"].str.rsplit("_", n=1).str[0]
    with ProcessPoolExecutor(w) as ex:
        noise = pd.concat(list(ex.map(noise_one, zip(idx["case"], idx["inject_time"]), chunksize=4)), ignore_index=True)
    noise = noise.merge(idx[["case", "system", "group"]], on="case")
    noise.to_parquet(PROCESSED_DIR / "normal_noise.parquet", index=False)
    jobs = []
    for r in idx.itertuples(index=False):
        ref = noise[(noise.system == r.system) & (noise.group != r.group)]
        jobs.append((r.case, ref.groupby("metric")["noise"].median()))
    with ProcessPoolExecutor(w) as ex:
        out = pd.concat(list(ex.map(score_one, jobs, chunksize=4)), ignore_index=True)
    out.to_parquet(PROCESSED_DIR / "anomaly_scores.parquet", index=False)
    print(out.shape)

"""Calcule la signature de chaque incident (indicateurs et services) à l'instant d'injection."""
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd

from src.config import PROCESSED_DIR
from src.data import case_index, read_metrics, window
from src.features import metric_features, service_features


def one(args):
    warnings.filterwarnings("ignore")
    case, dataset, system, suite, root, fault, t0 = args
    mf = metric_features(window(read_metrics(case), t0), t0)
    sf = service_features(mf)
    for d in (mf, sf):
        d["case"], d["dataset"], d["system"], d["suite"], d["fault"], d["root"] = case, dataset, system, suite, fault, root
    sf["label"] = (sf["service"] == root).astype(int)
    return mf, sf


if __name__ == "__main__":
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    idx = case_index()
    jobs = [(r.case, r.dataset, r.system, r.suite, r.root_cause_service, r.fault, int(r.inject_time))
            for r in idx.itertuples(index=False)]
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    mf = pd.concat([r[0] for r in res], ignore_index=True)
    sf = pd.concat([r[1] for r in res], ignore_index=True)
    mf.to_parquet(PROCESSED_DIR / "metric_features.parquet", index=False)
    sf.to_parquet(PROCESSED_DIR / "service_features.parquet", index=False)
    print(mf.shape, sf.shape, "racine absente des candidats :",
          int(sf.groupby("case")["label"].sum().eq(0).sum()), "cas")

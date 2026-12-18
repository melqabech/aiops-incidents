"""Télécharge les données RCAEval (copie Parquet Hugging Face) et le LLM local (GGUF).

    python scripts/download_data.py            # métriques + journaux (≈ 0,7 Go), sans les traces
    python scripts/download_data.py --llm      # + Qwen 2.5 3B Instruct (GGUF, ≈ 2 Go)
"""
import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from huggingface_hub import hf_hub_download, snapshot_download  # noqa: E402

from src.config import HF_REPO, RAW_DIR  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--llm", action="store_true")
args = ap.parse_args()
RAW_DIR.mkdir(parents=True, exist_ok=True)
snapshot_download(repo_id=HF_REPO, repo_type="dataset", local_dir=str(RAW_DIR), max_workers=8,
                  allow_patterns=["cases.parquet", "README.md", "re*/metrics.parquet", "re*/logs.parquet",
                                  "re*/inject_time.txt", "re*/root_cause.txt"])
if args.llm:
    out = ROOT / "models" / "llm"
    out.mkdir(parents=True, exist_ok=True)
    hf_hub_download("Qwen/Qwen2.5-3B-Instruct-GGUF", "qwen2.5-3b-instruct-q4_k_m.gguf", local_dir=str(out))
print("ok")

"""Base de connaissances et recherche documentaire (RAG).

Deux sources :
1. les runbooks et fiches d'architecture (knowledge_base/*.md), découpés par section ;
2. l'historique des incidents résolus : une fiche par incident passé (service, type de
   panne, indicateurs qui ont bougé, extraits de journaux).
Les textes sont vectorisés par un modèle d'embeddings multilingue (fastembed, ONNX, CPU) ;
la recherche est une similarité cosinus. Sans modèle d'embeddings disponible, un repli
TF-IDF garde le système utilisable hors ligne.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import KB_DIR

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # téléchargement HTTP classique (sans client Xet)
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@dataclass
class Doc:
    doc_id: str
    title: str
    text: str
    kind: str                     # runbook | architecture | incident
    meta: dict = field(default_factory=dict)


def _front_matter(md: str) -> tuple[dict, str]:
    meta = {}
    if md.startswith("---"):
        _, fm, body = md.split("---", 2)
        for line in fm.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        return meta, body
    return meta, md


def load_markdown_docs(kb_dir: Path = KB_DIR) -> list[Doc]:
    docs = []
    for p in sorted(kb_dir.rglob("*.md")):
        meta, body = _front_matter(p.read_text(encoding="utf-8"))
        kind = "runbook" if "runbooks" in p.parts else "architecture"
        title = meta.get("titre", p.stem)
        # découpage par section « ## » : un passage = une section, préfixée du titre
        parts = re.split(r"\n(?=## )", body.strip())
        head = parts[0]
        for i, sec in enumerate(parts[1:] or [head]):
            name = sec.splitlines()[0].lstrip("# ").strip()
            docs.append(Doc(f"{meta.get('id', p.stem)}#{i}", f"{title} : {name}",
                            f"{title}\n{sec.strip()}", kind, dict(meta, section=name)))
    return docs


class Embedder:
    """fastembed si disponible, sinon TF-IDF (même interface)."""

    def __init__(self, model_name: str | None = EMBED_MODEL, cache_dir: str | None = None):
        self.backend = "tfidf"
        self._tfidf = None
        self._model = None
        if model_name is None:
            return
        try:
            from fastembed import TextEmbedding
            self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)
            self.backend = model_name
        except Exception:
            self._model = None

    def fit(self, texts: list[str]):
        if self._model is None:
            from sklearn.feature_extraction.text import TfidfVectorizer
            self._tfidf = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True).fit(texts)
        return self

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._model is not None:
            v = np.array(list(self._model.embed(texts)), dtype=np.float32)
        else:
            v = self._tfidf.transform(texts).toarray().astype(np.float32)
        n = np.linalg.norm(v, axis=1, keepdims=True)
        return v / np.where(n == 0, 1, n)


class Index:
    def __init__(self, docs: list[Doc], embedder: Embedder):
        self.docs = docs
        self.embedder = embedder.fit([d.text for d in docs]) if embedder._model is None else embedder
        self.vectors = self.embedder.encode([d.text for d in docs])

    def search(self, query: str, k: int = 4, kind: str | None = None, exclude=None) -> list[tuple[Doc, float]]:
        q = self.embedder.encode([query])[0]
        sims = self.vectors @ q
        order = np.argsort(-sims)
        out = []
        for i in order:
            d = self.docs[i]
            if kind and d.kind != kind:
                continue
            if exclude and exclude(d):
                continue
            out.append((d, float(sims[i])))
            if len(out) == k:
                break
        return out


def incident_doc(case: str, system: str, service: str, fault: str, evidence: str) -> Doc:
    """Fiche d'un incident passé résolu (le libellé de la panne est connu après coup)."""
    from .config import FAULT_LABELS_FR, SYSTEMS
    label = FAULT_LABELS_FR.get(fault, fault)
    text = (f"Incident passé sur {SYSTEMS[system]['name']} : cause racine {service}, panne « {label} ».\n"
            f"Signes observés : {evidence}")
    return Doc(f"INC-{case}", f"Incident {case}", text, "incident",
               {"system": system, "service": service, "fault": fault, "case": case})

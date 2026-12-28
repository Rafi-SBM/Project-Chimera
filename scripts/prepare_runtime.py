"""Prepare reproducible runtime data without requiring ignored CSV files."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def prepare() -> None:
    bundle = ROOT / "data/runtime_bundle.tar.gz"
    bundle_url = os.getenv("DATA_BUNDLE_URL")
    if bundle_url:
        digest = os.getenv("DATA_BUNDLE_SHA256", "")
        if len(digest) != 64:
            raise RuntimeError("DATA_BUNDLE_SHA256 is required for a downloaded data bundle")
        with urllib.request.urlopen(bundle_url, timeout=60) as response, bundle.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        if hashlib.sha256(bundle.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Data bundle checksum mismatch")
    if bundle.exists():
        with tarfile.open(bundle) as archive:
            members = archive.getmembers() if bundle_url else [item for item in archive.getmembers() if not (ROOT / item.name).exists()]
            archive.extractall(ROOT, members=members, filter="data")
    target = ROOT / "data/SB_publication_expanded.csv"
    if not target.exists():
        source = ROOT / "data/publications_expanded.json"
        if not source.exists():
            source = ROOT / "nasa_osdr_publications.json"
        records = json.loads(source.read_text())
        columns = {"Title": "title", "Link": "link", "Abstract": "abstract", "Journal": "journal", "Year": "year", "DOI": "doi", "PMID": "pmid", "PMC_ID": "pmc_id"}
        with target.open("w") as output:
            writer = csv.DictWriter(output, fieldnames=list(columns))
            writer.writeheader()
            writer.writerows({name: record.get(key, "") for name, key in columns.items()} for record in records)
    text_cache = ROOT / "data/pmc_full_text_cache.json"
    db = ROOT / "data/evidence.sqlite3"
    if text_cache.exists() and not db.exists():
        cache = json.loads(text_cache.read_text())
        temporary = db.with_suffix(".building")
        with sqlite3.connect(temporary) as conn:
            conn.execute("CREATE TABLE full_text(pmcid TEXT PRIMARY KEY, full_text TEXT NOT NULL)")
            conn.executemany("INSERT INTO full_text VALUES (?, ?)",
                             ((key, value["full_text"]) for key, value in cache.items() if value.get("status") == "available" and value.get("full_text")))
        temporary.replace(db)
    if not (ROOT / "data/osdr_datasets.json").exists():
        raise RuntimeError("Missing OSDR dataset snapshot; run scripts/ingest_osdr_datasets.py")
    print("Runtime corpus and evidence store are ready.")
    if "--warm-models" in sys.argv:
        from backend.config import get_settings
        from langchain_huggingface import HuggingFaceEmbeddings
        from sentence_transformers import CrossEncoder
        settings = get_settings()
        if settings.enable_semantic_search:
            HuggingFaceEmbeddings(model_name=settings.embedding_model, model_kwargs={"device": settings.embedding_device})
        if settings.enable_reranking:
            CrossEncoder(settings.reranker_model)
        print("Embedding and reranking models are cached.")


if __name__ == "__main__":
    prepare()

"""Package the local scientific corpus for a reproducible cloud/container build."""
import hashlib
import json
from pathlib import Path
import tarfile
from prepare_runtime import prepare

prepare()
root = Path(__file__).resolve().parents[1]
bundle = root / "data/runtime_bundle.tar.gz"
paths = ["data/SB_publication_expanded.csv", "data/osdr_datasets.json", "data/evidence.sqlite3", "data/faiss_index_broad", "data/publication_corpus_manifest.json", "data/pubmed_records.sqlite3", "data/graph_communities.json", "data/pubmed_identity_report.json"]
with tarfile.open(bundle, "w:gz") as archive:
    for path in paths:
        if (root / path).exists():
            archive.add(root / path, arcname=path)
manifest = {"file": bundle.name, "bytes": bundle.stat().st_size, "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest()}
(root / "data/runtime_bundle_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps(manifest, indent=2))

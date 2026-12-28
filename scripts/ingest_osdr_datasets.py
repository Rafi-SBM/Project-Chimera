#!/usr/bin/env python3
"""Ingest NASA OSDR/GeneLab dataset metadata from the public BIOdata API.

The API exposes a dataset listing and one metadata endpoint per accession. This
script stores normalized metadata, keeps a resumable raw cache, and never
downloads the underlying experimental files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import requests


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://visualization.osdr.nasa.gov/biodata/api/v2"
DEFAULT_OUTPUT = ROOT / "data" / "osdr_datasets.json"
DEFAULT_CACHE = ROOT / "data" / "osdr_dataset_metadata_cache.json"


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def as_text(value: Any) -> str:
    if isinstance(value, list):
        return "; ".join(clean(item) for item in value if clean(item))
    if isinstance(value, dict):
        return "; ".join(f"{clean(key)}: {as_text(item)}" for key, item in value.items() if as_text(item))
    return clean(value)


def normalize(accession: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    record = payload.get(accession, payload)
    metadata = record.get("metadata", {}) if isinstance(record, dict) else {}
    if not isinstance(metadata, dict):
        metadata = {}
    identifiers = metadata.get("identifiers", [])
    if not isinstance(identifiers, list):
        identifiers = [identifiers]
    mission = metadata.get("mission", {})
    mission_name = mission.get("name", "") if isinstance(mission, dict) else mission
    title = metadata.get("study title") or metadata.get("project title") or accession
    description = metadata.get("study description") or metadata.get("study protocol description") or ""
    return {
        "accession": accession,
        "dataset_id": accession,
        "identifiers": [clean(item) for item in identifiers if clean(item)],
        "title": clean(title),
        "description": as_text(description)[:12000],
        "organism": clean(metadata.get("organism")),
        "material_type": as_text(metadata.get("material type")),
        "mission": clean(mission_name),
        "project_type": clean(metadata.get("project type")),
        "factor_names": as_text(metadata.get("study factor name")),
        "assay_types": as_text(metadata.get("study assay technology type")),
        "source": "NASA OSDR/GeneLab",
        "url": f"https://osdr.nasa.gov/bio/repo/data/studies/{accession}",
        "api_url": f"{BASE_URL}/dataset/{accession}/",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--delay", type=float, default=0.1)
    parser.add_argument("--limit", type=int, default=0, help="Only ingest the first N datasets")
    args = parser.parse_args()
    if args.delay < 0 or args.limit < 0:
        parser.error("delay and limit cannot be negative")

    with requests.Session() as session:
        listing_response = session.get(f"{BASE_URL}/datasets/", timeout=(15, 60), headers={"User-Agent": "Project-Chimera/1.0"})
        listing_response.raise_for_status()
        listing = listing_response.json()
        accessions = sorted(listing.keys(), key=lambda value: int(re.search(r"\d+", value).group(0)) if re.search(r"\d+", value) else value)
        if args.limit:
            accessions = accessions[: args.limit]
        cache: Dict[str, Any] = {}
        if args.cache.exists():
            try:
                cache = json.loads(args.cache.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cache = {}
        print(f"OSDR listing contains {len(listing):,} datasets; ingesting {len(accessions):,}.")
        for index, accession in enumerate(accessions, start=1):
            if accession not in cache:
                url = listing[accession].get("REST_URL") or f"{BASE_URL}/dataset/{accession}/"
                try:
                    response = session.get(url, timeout=(15, 90), headers={"User-Agent": "Project-Chimera/1.0"})
                    response.raise_for_status()
                    cache[accession] = response.json()
                except (requests.RequestException, ValueError) as exc:
                    cache[accession] = {"error": str(exc)}
                if args.delay:
                    time.sleep(args.delay)
                if index % 25 == 0:
                    atomic_json(args.cache, cache)
                    print(f"Fetched {index:,}/{len(accessions):,} dataset records")
        atomic_json(args.cache, cache)

    records = [normalize(accession, cache[accession]) for accession in accessions if isinstance(cache.get(accession), dict) and not cache[accession].get("error")]
    atomic_json(args.output, records)
    print(f"Saved {len(records):,} normalized OSDR dataset records to {args.output}")
    print(f"Raw metadata cache: {args.cache}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

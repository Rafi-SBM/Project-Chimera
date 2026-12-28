#!/usr/bin/env python3
"""Fetch available PMC full text for the expanded corpus.

This does not bypass access controls. It only requests records already exposed
through the public PMC API, caches each result, and records unavailable/error
status per publication. Full text is kept in the JSON evidence snapshot and is
not blindly inserted into the dense index.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

import requests


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "publications_expanded.json"
CACHE = ROOT / "data" / "pmc_full_text_cache.json"
BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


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


def fetch(session: requests.Session, ids: List[str], delay: float) -> Dict[str, Dict[str, Any]]:
    params: Dict[str, Any] = {
        "db": "pmc",
        "id": ",".join(item.removeprefix("PMC") for item in ids),
        "retmode": "xml",
        "rettype": "full",
    }
    email = os.getenv("NCBI_TOOL_EMAIL", "").strip()
    api_key = os.getenv("NCBI_API_KEY", "").strip()
    if email:
        params["email"] = email
    if api_key:
        params["api_key"] = api_key
    response = session.get(BASE_URL, params=params, headers={"User-Agent": "Project-Chimera/1.0"}, timeout=(15, 120))
    response.raise_for_status()
    root = ET.fromstring(response.text)
    result: Dict[str, Dict[str, Any]] = {}
    for article in root.findall(".//article"):
        identifiers = {
            clean(node.attrib.get("pub-id-type")): clean(node.text)
            for node in article.findall(".//article-id")
        }
        pmc_id = identifiers.get("pmc", "") or identifiers.get("pmcid", "")
        if pmc_id and not pmc_id.upper().startswith("PMC"):
            pmc_id = f"PMC{pmc_id}"
        body = article.find(".//body")
        full_text = clean(" ".join(body.itertext())) if body is not None else ""
        result[pmc_id.upper()] = {
            "pmc_id": pmc_id.upper(),
            "full_text": full_text,
            "status": "available" if full_text else "no_body",
        }
    for pmc_id in ids:
        result.setdefault(pmc_id.upper(), {"pmc_id": pmc_id.upper(), "full_text": "", "status": "not_returned"})
    if delay:
        time.sleep(delay)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--delay", type=float, default=0.34)
    parser.add_argument("--limit", type=int, default=0, help="Only fetch the first N uncached PMC records")
    args = parser.parse_args()
    records = json.loads(args.input.read_text(encoding="utf-8"))
    cache: Dict[str, Dict[str, Any]] = {}
    if args.cache.exists():
        try:
            cache = json.loads(args.cache.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cache = {}
    pmc_ids = sorted({str(record.get("pmc_id", "")).upper() for record in records if record.get("pmc_id")})
    pending = [pmc_id for pmc_id in pmc_ids if pmc_id not in cache]
    if args.limit > 0:
        pending = pending[:args.limit]
    print(f"PMC records in corpus: {len(pmc_ids):,}; uncached: {len(pending):,}")
    with requests.Session() as session:
        for start in range(0, len(pending), args.batch_size):
            batch = pending[start : start + args.batch_size]
            try:
                cache.update(fetch(session, batch, args.delay))
            except (requests.RequestException, ET.ParseError, ValueError) as exc:
                for pmc_id in batch:
                    cache[pmc_id] = {"pmc_id": pmc_id, "full_text": "", "status": "error", "error": str(exc)}
            atomic_json(args.cache, cache)
            print(f"Processed {min(start + len(batch), len(pending)):,}/{len(pending):,} PMC records")

    for record in records:
        item = cache.get(str(record.get("pmc_id", "")).upper())
        if item:
            record["full_text_status"] = item.get("status", "unknown")
            if item.get("full_text"):
                record["full_text"] = item["full_text"]
    atomic_json(args.input, records)
    available = sum(bool(record.get("full_text")) for record in records)
    manifest = args.input.parent / "publication_corpus_manifest.json"
    if manifest.exists():
        try:
            manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest_payload = {}
        manifest_payload.update({
            "pmc_records_in_corpus": len(pmc_ids),
            "full_text_available": available,
            "full_text_cache": str(args.cache),
        })
        atomic_json(manifest, manifest_payload)
    print(f"Full text available for {available:,}/{len(records):,} records")
    print(f"Cache: {args.cache}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

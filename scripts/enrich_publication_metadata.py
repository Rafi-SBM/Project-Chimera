"""Enrich the local PMC publication snapshot with verifiable metadata.

The application can safely operate on title-only records, but it must not
claim grounded scientific analysis until abstracts are available. This script
uses the public NCBI PMC efetch endpoint, keeps a resumable local cache, and
rewrites the two local corpus files atomically only after enrichment finishes.

Examples:
    python scripts/enrich_publication_metadata.py --limit 5
    python scripts/enrich_publication_metadata.py
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List

import requests


ROOT = Path(__file__).resolve().parents[1]
PUBLICATION_JSON = ROOT / "nasa_osdr_publications.json"
PUBLICATION_CSV = ROOT / "data" / "SB_publication_PMC.csv"
CACHE_FILE = ROOT / "data" / "pmc_metadata_cache.json"
EUTILS_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


def atomic_json_write(path: Path, payload: Any) -> None:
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


def normalized_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return re.sub(r"\s+", " ", " ".join(element.itertext())).strip()


def first_text(article: ET.Element, path: str) -> str:
    return normalized_text(article.find(path))


def parse_article(article: ET.Element, pmc_id: str) -> Dict[str, Any]:
    abstract_parts = [normalized_text(node) for node in article.findall(".//abstract")]
    abstract = "\n\n".join(part for part in abstract_parts if part)
    pub_date = article.find(".//pub-date")
    year = ""
    if pub_date is not None:
        year = first_text(pub_date, "year")
        if not year:
            year = first_text(pub_date, "day")[:4]

    identifiers = {
        str(node.attrib.get("pub-id-type", "")): normalized_text(node)
        for node in article.findall(".//article-id")
    }
    return {
        "pmc_id": pmc_id,
        "pmid": identifiers.get("pmid", ""),
        "doi": identifiers.get("doi", ""),
        "journal": first_text(article, ".//journal-title"),
        "year": year,
        "abstract": abstract,
        "status": "enriched" if abstract else "no_abstract",
    }


def fetch_metadata_batch(
    session: requests.Session,
    pmc_ids: List[str],
    retries: int = 3,
) -> Dict[str, Dict[str, Any]]:
    """Fetch multiple PMC records in one NCBI request."""
    params = {
        "db": "pmc",
        "id": ",".join(pmc_id.removeprefix("PMC") for pmc_id in pmc_ids),
        "rettype": "abstract",
        "retmode": "xml",
    }
    api_key = os.getenv("NCBI_API_KEY", "").strip()
    email = os.getenv("NCBI_TOOL_EMAIL", "").strip()
    if api_key:
        params["api_key"] = api_key
    if email:
        params["email"] = email

    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            response = session.get(
                EUTILS_URL,
                params=params,
                headers={"User-Agent": "Project-Chimera/1.0 (publication-enrichment)"},
                timeout=(10, 45),
            )
            response.raise_for_status()
            root = ET.fromstring(response.text)
            results: Dict[str, Dict[str, Any]] = {}
            for article in root.findall(".//article"):
                identifiers = {
                    str(node.attrib.get("pub-id-type", "")): normalized_text(node)
                    for node in article.findall(".//article-id")
                }
                returned_pmc = identifiers.get("pmc", "") or identifiers.get("pmcid", "")
                if returned_pmc and not returned_pmc.upper().startswith("PMC"):
                    returned_pmc = f"PMC{returned_pmc}"
                if returned_pmc:
                    results[returned_pmc.upper()] = parse_article(article, returned_pmc.upper())
            for pmc_id in pmc_ids:
                if pmc_id not in results:
                    results[pmc_id] = {
                        "pmc_id": pmc_id,
                        "pmid": "",
                        "doi": "",
                        "journal": "",
                        "year": "",
                        "abstract": "",
                        "status": "error",
                        "error": "NCBI returned no matching article",
                    }
            return results
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(2**attempt)
    return {
        pmc_id: {
            "pmc_id": pmc_id,
            "pmid": "",
            "doi": "",
            "journal": "",
            "year": "",
            "abstract": "",
            "status": "error",
            "error": str(last_error),
        }
        for pmc_id in pmc_ids
    }


def load_records() -> List[Dict[str, Any]]:
    with PUBLICATION_JSON.open(encoding="utf-8") as handle:
        records = json.load(handle)
    if not isinstance(records, list):
        raise ValueError("Publication JSON must contain a list")
    return records


def load_cache() -> Dict[str, Dict[str, Any]]:
    if not CACHE_FILE.exists():
        return {}
    try:
        with CACHE_FILE.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_outputs(records: Iterable[Dict[str, Any]]) -> None:
    records = list(records)
    atomic_json_write(PUBLICATION_JSON, records)

    PUBLICATION_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["Title", "Link", "Abstract", "Journal", "Year", "DOI", "PMID", "EnrichmentStatus"]
    fd, tmp_name = tempfile.mkstemp(prefix=f".{PUBLICATION_CSV.name}.", dir=PUBLICATION_CSV.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for record in records:
                writer.writerow(
                    {
                        "Title": record.get("title", ""),
                        "Link": record.get("link", ""),
                        "Abstract": record.get("abstract", ""),
                        "Journal": record.get("journal", ""),
                        "Year": record.get("year", ""),
                        "DOI": record.get("doi", ""),
                        "PMID": record.get("pmid", ""),
                        "EnrichmentStatus": record.get("enrichment_status", "unknown"),
                    }
                )
        os.replace(tmp_name, PUBLICATION_CSV)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="Only process the first N records")
    parser.add_argument("--delay", type=float, default=0.34, help="Seconds between NCBI requests")
    args = parser.parse_args()

    records = load_records()
    cache = load_cache()
    selected = records[: args.limit] if args.limit > 0 else records
    session = requests.Session()
    started = time.time()
    fetched = 0
    enriched = 0
    failed = 0

    pending: List[str] = []
    for record in selected:
        pmc_id = str(record.get("pmc_id", "")).strip().upper()
        if pmc_id and (not cache.get(pmc_id) or cache[pmc_id].get("status") == "error"):
            pending.append(pmc_id)

    batch_size = 20
    for batch_start in range(0, len(pending), batch_size):
        batch = pending[batch_start : batch_start + batch_size]
        if fetched:
            time.sleep(max(args.delay, 0.0))
        cache.update(fetch_metadata_batch(session, batch))
        fetched += len(batch)
        atomic_json_write(CACHE_FILE, cache)
        print(f"Fetched batch {batch_start + 1}-{batch_start + len(batch)} of {len(pending)}", flush=True)

    for index, record in enumerate(selected, start=1):
        pmc_id = str(record.get("pmc_id", "")).strip().upper()
        if not pmc_id:
            record["enrichment_status"] = "missing_pmc_id"
            failed += 1
            continue

        metadata = cache.get(pmc_id, {})

        record.update(
            {
                "abstract": metadata.get("abstract", ""),
                "journal": metadata.get("journal", ""),
                "year": metadata.get("year", ""),
                "doi": metadata.get("doi", ""),
                "pmid": metadata.get("pmid", ""),
                "enrichment_status": metadata.get("status", "error"),
            }
        )
        if record["enrichment_status"] == "enriched":
            enriched += 1
        else:
            failed += 1
        print(f"[{index}/{len(selected)}] {pmc_id}: {record['enrichment_status']}", flush=True)

    atomic_json_write(CACHE_FILE, cache)
    if args.limit > 0:
        print("Partial run complete; output files were not rewritten. Use the full run to commit enrichment.")
        return 0

    write_outputs(records)
    elapsed = round(time.time() - started, 1)
    print(f"Enriched {enriched}/{len(selected)} records; {failed} need review; fetched {fetched} records in {elapsed}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

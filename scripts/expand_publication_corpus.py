#!/usr/bin/env python3
"""Expand the local publication corpus from the official NCBI PubMed API.

The default query is deliberately NASA-attributed space-biology literature,
not an unsupported claim that it represents every space-biology paper. The
script is resumable, deduplicates against the existing local snapshot, keeps
source/query provenance, and writes a CSV that the application can select via
PUBLICATION_CSV_FILE.

Examples:
    ./venv/bin/python scripts/expand_publication_corpus.py --max-results 1346
    ./venv/bin/python scripts/expand_publication_corpus.py --query '...' --max-results 5000
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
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
BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
DEFAULT_QUERY = (
    '((NASA[Affiliation] OR GeneLab[Title/Abstract] OR OSDR[Title/Abstract]) '
    'AND (spaceflight[Title/Abstract] OR "space flight"[Title/Abstract] '
    'OR microgravity[Title/Abstract] OR "space radiation"[Title/Abstract]))'
)


def atomic_write(path: Path, payload: Any) -> None:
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


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalized_title(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def year_from_article(article: ET.Element) -> str:
    year = clean_text(article.findtext(".//PubDate/Year"))
    if year:
        return year
    medline_date = clean_text(article.findtext(".//PubDate/MedlineDate"))
    match = re.search(r"\b(19|20)\d{2}\b", medline_date)
    return match.group(0) if match else ""


def parse_article(article: ET.Element, query: str) -> Dict[str, Any]:
    medline = article.find("./MedlineCitation")
    pmid = clean_text(medline.findtext("./PMID") if medline is not None else "")
    title = clean_text(article.findtext(".//ArticleTitle"))
    abstract_parts = []
    for node in article.findall(".//Abstract/AbstractText"):
        text = clean_text("".join(node.itertext()))
        label = clean_text(node.attrib.get("Label"))
        if text:
            abstract_parts.append(f"{label}: {text}" if label else text)

    identifiers = {
        clean_text(node.attrib.get("IdType")): clean_text(node.text)
        for node in article.findall(".//PubmedData/ArticleIdList/ArticleId")
    }
    pmc_id = identifiers.get("pmc", "")
    if pmc_id and not pmc_id.upper().startswith("PMC"):
        pmc_id = f"PMC{pmc_id}"
    doi = identifiers.get("doi", "")
    url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc_id}/" if pmc_id else f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    abstract = "\n\n".join(abstract_parts)
    return {
        "title": title,
        "link": url,
        "pmc_id": pmc_id,
        "pmid": pmid,
        "doi": doi,
        "journal": clean_text(article.findtext(".//Journal/Title")),
        "year": year_from_article(article),
        "abstract": abstract,
        "enrichment_status": "enriched" if abstract else "no_abstract",
        "source": "NCBI PubMed",
        "source_query": query,
    }


def api_params(args: argparse.Namespace, **extra: Any) -> Dict[str, Any]:
    params = dict(extra)
    email = os.getenv("NCBI_TOOL_EMAIL", "").strip()
    api_key = os.getenv("NCBI_API_KEY", "").strip()
    if email:
        params["email"] = email
    if api_key:
        params["api_key"] = api_key
    return params


def request_with_retries(session: requests.Session, endpoint: str, params: Dict[str, Any], retries: int = 4) -> str:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            response = session.get(endpoint, params=params, timeout=(15, 90), headers={"User-Agent": "Project-Chimera/1.0"})
            response.raise_for_status()
            return response.text
        except requests.RequestException as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(2**attempt)
    raise RuntimeError(f"NCBI request failed after {retries} attempts: {last_error}")


def search_ids(session: requests.Session, args: argparse.Namespace) -> List[str]:
    payload = request_with_retries(
        session,
        f"{BASE_URL}/esearch.fcgi",
        api_params(args, db="pubmed", term=args.query, retmode="json", retmax=args.max_results, retstart=0),
    )
    result = json.loads(payload)["esearchresult"]
    total = int(result.get("count", 0))
    ids = [str(item) for item in result.get("idlist", [])]
    print(f"NCBI PubMed query matched {total:,} records; fetching {len(ids):,}.")
    return ids


def fetch_articles(session: requests.Session, ids: List[str], args: argparse.Namespace) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for start in range(0, len(ids), args.batch_size):
        batch = ids[start : start + args.batch_size]
        xml = request_with_retries(
            session,
            f"{BASE_URL}/efetch.fcgi",
            api_params(args, db="pubmed", id=",".join(batch), retmode="xml", rettype="abstract"),
        )
        root = ET.fromstring(xml)
        records.extend(parse_article(article, args.query) for article in root.findall("./PubmedArticle"))
        print(f"Fetched {min(start + len(batch), len(ids)):,}/{len(ids):,} PubMed records")
        if start + args.batch_size < len(ids):
            time.sleep(args.delay)
    return records


def load_existing(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, list) else []


def deduplicate(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_key: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for raw in records:
        record = dict(raw)
        record["title"] = clean_text(record.get("title"))
        record["pmid"] = clean_text(record.get("pmid"))
        record["pmc_id"] = clean_text(record.get("pmc_id") or record.get("pmcId"))
        record["doi"] = clean_text(record.get("doi"))
        record["abstract"] = clean_text(record.get("abstract"))
        key = (
            f"pmid:{record['pmid']}" if record["pmid"] else
            f"doi:{record['doi'].lower()}" if record["doi"] else
            f"title:{normalized_title(record['title'])}"
        )
        if key not in by_key:
            by_key[key] = record
            order.append(key)
            continue
        current = by_key[key]
        # Prefer the record with an abstract and preserve non-empty identifiers.
        if len(record.get("abstract", "")) > len(current.get("abstract", "")):
            merged = {**current, **record}
        else:
            merged = {**record, **current}
        # Preserve separately acquired PMC full text when refreshing abstracts
        # or adding a newer source record for the same paper.
        for field in ("full_text", "full_text_status"):
            if current.get(field) and not merged.get(field):
                merged[field] = current[field]
        for field in ("pmid", "pmc_id", "doi", "journal", "year", "link", "source", "source_query"):
            if not merged.get(field):
                merged[field] = record.get(field) or current.get(field) or ""
        merged["enrichment_status"] = "enriched" if merged.get("abstract") else "no_abstract"
        by_key[key] = merged
    return [by_key[key] for key in order]


def write_csv(path: Path, records: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            fieldnames = ["Title", "Link", "Abstract", "Journal", "Year", "DOI", "PMID", "EnrichmentStatus", "PMC_ID", "Source", "SourceQuery"]
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for record in records:
                writer.writerow({
                    "Title": record.get("title", ""),
                    "Link": record.get("link", ""),
                    "Abstract": record.get("abstract", ""),
                    "Journal": record.get("journal", ""),
                    "Year": record.get("year", ""),
                    "DOI": record.get("doi", ""),
                    "PMID": record.get("pmid", ""),
                    "EnrichmentStatus": record.get("enrichment_status", "unknown"),
                    "PMC_ID": record.get("pmc_id", ""),
                    "Source": record.get("source", ""),
                    "SourceQuery": record.get("source_query", ""),
                })
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default=DEFAULT_QUERY)
    parser.add_argument("--max-results", type=int, default=1346)
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--delay", type=float, default=0.34)
    parser.add_argument("--existing", type=Path, default=ROOT / "nasa_osdr_publications.json")
    parser.add_argument("--output-json", type=Path, default=ROOT / "data" / "publications_expanded.json")
    parser.add_argument("--output-csv", type=Path, default=ROOT / "data" / "SB_publication_expanded.csv")
    parser.add_argument("--manifest", type=Path, default=ROOT / "data" / "publication_corpus_manifest.json")
    args = parser.parse_args()
    if args.max_results < 1 or args.batch_size < 1 or args.delay < 0:
        parser.error("max-results and batch-size must be positive; delay cannot be negative")

    started = time.time()
    with requests.Session() as session:
        ids = search_ids(session, args)
        fetched = fetch_articles(session, ids, args)
    records = deduplicate(load_existing(args.existing) + fetched)
    for index, record in enumerate(records):
        record.setdefault("record_id", hashlib.sha1((record.get("pmid") or record.get("title", str(index))).encode()).hexdigest()[:16])
    atomic_write(args.output_json, records)
    write_csv(args.output_csv, records)
    with_abstracts = sum(bool(record.get("abstract")) for record in records)
    atomic_write(args.manifest, {
        "source": "NCBI PubMed",
        "query": args.query,
        "matched_by_ncbi": len(ids),
        "fetched_from_ncbi": len(fetched),
        "merged_unique_records": len(records),
        "records_with_abstract": with_abstracts,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "metadata_only": True,
        "full_text_note": "Full text is retained separately only when PMC access permits it.",
    })
    print(f"Merged corpus: {len(records):,} unique records; abstracts: {with_abstracts:,}; elapsed: {time.time() - started:.1f}s")
    print(f"JSON: {args.output_json}")
    print(f"CSV:  {args.output_csv}")
    print(f"Manifest: {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

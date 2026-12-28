"""Resolve article identities and structured metadata against NCBI PubMed EFetch."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx

from backend.config import get_settings

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'


def text(element: ET.Element | None) -> str:
    return '' if element is None else ' '.join(''.join(element.itertext()).split())


def normalize_title(value: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', value.casefold()).strip()


def article_identity_matches(publication: dict[str, Any], record: dict[str, Any]) -> bool:
    """Use the same conservative identity rule before retrieval and after refresh."""
    local = normalize_title(str(publication.get('title', '')))
    remote = normalize_title(str(record.get('title', '')))
    if not local or not remote or SequenceMatcher(None, local, remote).ratio() < 0.9:
        return False
    local_pmc = str(publication.get('pmcid') or '').upper().removeprefix('PMC')
    remote_pmc = str(record.get('pmcid') or '').upper().removeprefix('PMC')
    return not (local_pmc and remote_pmc and local_pmc != remote_pmc)


def parse_pubmed_xml(payload: str) -> dict[str, dict[str, Any]]:
    if '<!ENTITY' in payload:
        raise ValueError('Unexpected XML entity definition')
    records = {}
    for node in ET.fromstring(payload).findall('.//PubmedArticle'):
        pmid = text(node.find('./MedlineCitation/PMID'))
        article = node.find('./MedlineCitation/Article')
        if not re.fullmatch(r'\d+', pmid) or article is None:
            continue
        identifiers = {entry.get('IdType'): text(entry) for entry in node.findall('./PubmedData/ArticleIdList/ArticleId')}
        authors = []
        for author in article.findall('./AuthorList/Author'):
            name = text(author.find('CollectiveName')) or ' '.join(filter(None, [text(author.find('ForeName')), text(author.find('LastName'))]))
            if name:
                authors.append({'name': name, 'orcid': next((text(entry) for entry in author.findall('Identifier') if entry.get('Source', '').upper() == 'ORCID'), '')})
        terms = [{'id': term.get('UI', ''), 'name': text(term)} for term in node.findall('./MedlineCitation/MeshHeadingList/MeshHeading/DescriptorName')]
        chemicals = [{'id': term.get('UI', ''), 'name': text(term)} for term in node.findall('./MedlineCitation/ChemicalList/Chemical/NameOfSubstance')]
        records[pmid] = {
            'pmid': pmid, 'title': text(article.find('ArticleTitle')),
            'abstract': '\n'.join(text(part) for part in article.findall('./Abstract/AbstractText')),
            'pmcid': identifiers.get('pmc', ''), 'doi': identifiers.get('doi', ''),
            'journal': text(article.find('./Journal/Title')), 'journal_issn': text(article.find('./Journal/ISSN')),
            'authors': authors, 'mesh_terms': terms, 'chemicals': chemicals,
            'publication_types': [text(part) for part in article.findall('./PublicationTypeList/PublicationType')],
            'source': 'NCBI PubMed EFetch', 'verified_at': datetime.now(timezone.utc).isoformat(),
        }
    return records


class PubMedVerifier:
    def __init__(self, path: Path | None = None):
        self.settings = get_settings()
        self.path = path or ROOT / self.settings.pubmed_cache_file
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10) as connection:
            connection.execute('CREATE TABLE IF NOT EXISTS records(pmid TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at REAL NOT NULL)')

    def cached(self, pmids: list[str] | None = None) -> dict[str, dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=10) as connection:
            if pmids is None:
                rows = connection.execute('SELECT pmid,payload,fetched_at FROM records').fetchall()
            else:
                if not pmids:
                    return {}
                rows = connection.execute(f'SELECT pmid,payload,fetched_at FROM records WHERE pmid IN ({",".join("?" for _ in pmids)})', pmids).fetchall()
        return {pmid: {**json.loads(payload), '_fetched_at': fetched} for pmid, payload, fetched in rows}

    def fetch(self, pmids: list[str]) -> dict[str, dict[str, Any]]:
        pmids = list(dict.fromkeys(value for value in pmids if re.fullmatch(r'\d+', value)))[:200]
        if not pmids:
            return {}
        with httpx.Client(timeout=httpx.Timeout(self.settings.pubmed_timeout_seconds, connect=5)) as client:
            response = client.get(ENDPOINT, params={'db': 'pubmed', 'id': ','.join(pmids), 'retmode': 'xml', 'tool': 'ProjectChimera'})
            response.raise_for_status()
        records = parse_pubmed_xml(response.text)
        now = time.time()
        with sqlite3.connect(self.path, timeout=10) as connection:
            connection.executemany('INSERT OR REPLACE INTO records VALUES (?,?,?)', [(pmid, json.dumps(record), now) for pmid, record in records.items()])
        return records

    def verify(self, publications: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ids = [str(pub.get('pmid', '')) for pub in publications if re.fullmatch(r'\d+', str(pub.get('pmid', '')))]
        records = self.cached(ids)
        cutoff = time.time() - self.settings.pubmed_verification_max_age_days * 86400
        missing = [pmid for pmid in ids if records.get(pmid, {}).get('_fetched_at', 0) < cutoff]
        unresolved = set()
        if missing and self.settings.allow_live_pubmed_verification:
            try:
                fetched = self.fetch(missing)
                unresolved = set(missing) - set(fetched)
                records.update({pmid: {**record, '_fetched_at': time.time()} for pmid, record in fetched.items()})
            except (httpx.HTTPError, ValueError, ET.ParseError):
                pass  # Stale or absent records remain explicitly unverified.
        results = []
        for publication in publications:
            pub = dict(publication)
            pmid = str(pub.get('pmid', ''))
            record = records.get(pmid)
            status = 'unverified'
            reason = 'No current PubMed identity record is available'
            if not re.fullmatch(r'\d+', pmid):
                reason = 'No PMID is present'
            elif pmid in unresolved:
                status, reason = 'not_found', 'PubMed did not return this PMID'
            elif record:
                if not article_identity_matches(pub, record):
                    status, reason = 'mismatch', 'Article title or PMCID does not match the resolved PMID'
                elif record.get('_fetched_at', 0) >= cutoff:
                    status, reason = 'verified', 'PMID resolved with matching article identity'
                    pub['pmcid'] = record.get('pmcid', '')
                    pub['abstract'] = record.get('abstract', '')
                    pub['canonical_url'] = f'https://pubmed.ncbi.nlm.nih.gov/{pmid}/'
                    pub['url'] = pub['canonical_url']
                else:
                    status, reason = 'stale', 'The cached identity record needs refresh'
            pub['identity_verification'] = {'status': status, 'reason': reason, 'pmid': pmid,
                'verified_at': record.get('verified_at') if record else None, 'source': 'NCBI PubMed EFetch'}
            results.append(pub)
        return results

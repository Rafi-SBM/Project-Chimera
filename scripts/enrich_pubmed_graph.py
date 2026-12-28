"""Cache canonical PubMed identities, MeSH terms, chemicals, and author metadata."""
import argparse
import csv
import sys
import time
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.pubmed import PubMedVerifier
from backend.config import get_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--batch-size', type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 200 or args.limit < 0:
        parser.error('Use a batch size of 1–200 and a nonnegative limit')
    with (ROOT / get_settings().publication_csv_file).open() as handle:
        rows = list(csv.DictReader(handle))
    ids = list(dict.fromkeys(row['PMID'] for row in rows if row.get('PMID', '').isdigit()))
    if args.limit:
        ids = ids[:args.limit]
    verifier = PubMedVerifier()
    existing = verifier.cached(ids)
    cutoff = time.time() - get_settings().pubmed_verification_max_age_days * 86400
    missing = [pmid for pmid in ids if existing.get(pmid, {}).get('_fetched_at', 0) < cutoff]
    completed = 0
    for start in range(0, len(missing), args.batch_size):
        batch = missing[start:start + args.batch_size]
        for attempt in range(3):
            try:
                fetched = verifier.fetch(batch)
                completed += len(fetched)
                break
            except Exception as exc:
                if attempt == 2:
                    print(f'Batch failed: {type(exc).__name__}', flush=True)
                else:
                    time.sleep(2 ** attempt)
        print(f'Cached {completed}/{len(missing)} requested new records; {len(existing)} already cached', flush=True)
        time.sleep(0.4)  # Below NCBI's unauthenticated 3 requests/second limit.
    print(f'Canonical records stored: {len(verifier.cached())}', flush=True)
    selected_ids = set(ids)
    publications = [{'pmid':row.get('PMID',''), 'pmcid':row.get('PMC_ID',''),
                     'title':row.get('Title','')} for row in rows if row.get('PMID') in selected_ids]
    checked = verifier.verify(publications)
    canonical = verifier.cached(ids)
    report = {'checked':len(checked), 'statuses':dict(Counter(pub['identity_verification']['status'] for pub in checked)),
              'policy':'Title similarity >= 0.90 and compatible PMCID; mismatches excluded from research briefs',
              'mismatches':[{'pmid':pub['pmid'],'local_title':pub['title'],
                             'pubmed_title':canonical.get(pub['pmid'],{}).get('title',''),
                             'reason':pub['identity_verification']['reason']}
                            for pub in checked if pub['identity_verification']['status']=='mismatch']}
    (ROOT / 'data/pubmed_identity_report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(f'Identity report: {report["statuses"]}',flush=True)

if __name__ == '__main__':
    main()

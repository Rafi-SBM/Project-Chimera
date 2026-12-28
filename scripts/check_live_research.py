"""Exercise the running app's streamed workflow and save an honest check report.

Requires the local backend and configured model. No second model/index process
is started. Cached answers are reported explicitly rather than counted as new
agent executions. This checks software contracts, not scientific correctness.
"""
from __future__ import annotations
import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = {'orchestrator','nasa_data','librarian','cartographer','analyst','communicator','reviewer','auditor'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--question',default='How does microgravity affect bone loss in mice?')
    parser.add_argument('--persona',default='Research Scientist')
    parser.add_argument('--output',default='data/live_research_check.json')
    parser.add_argument('--expect-no-evidence',action='store_true')
    args = parser.parse_args()
    params = urllib.parse.urlencode({'question':args.question,'persona':args.persona})
    started = time.monotonic();logs = [];result = None;errors = []
    with urllib.request.urlopen(args.base_url.rstrip('/')+'/query/stream?'+params,timeout=30) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith('data: '):
                continue
            event = json.loads(line[6:])
            if event['type']=='log':
                logs.append(event['message']);print(event['message'],flush=True)
            elif event['type']=='result':
                result = event
            elif event['type']=='error':
                errors.append(event['message'])
    result = result or {}
    roles = [item['agent_id'] for item in result.get('agent_decisions',[])]
    evidence = result.get('evidence',[]);audit = result.get('audit') or {}
    if not result:
        errors.append('No research result was returned')
    if set(roles) != ROLES:
        errors.append('The response does not contain all eight workflow roles')
    if args.expect_no_evidence:
        if evidence or audit.get('is_grounded') or result.get('brief',{}).get('analysis_method')!='No Data':
            errors.append('An unsupported question should return no scientific finding')
    else:
        if not evidence or any(p.get('identity_verification',{}).get('status')!='verified' for p in evidence):
            errors.append('Source identity verification incomplete')
        if not audit.get('is_grounded'):
            errors.append('Source quote audit did not pass')
        if result.get('persona_synthesis',{}).get('status')!='generated':
            errors.append('Audience synthesis did not complete')
    report = {'question':args.question,'persona':args.persona,'seconds':round(time.monotonic()-started,3),
              'cached_answer':any('Cache hit:' in line for line in logs),
              'roles':roles,'expected_no_evidence':args.expect_no_evidence,
              'source_pmids':[p.get('pmid') for p in evidence],
              'audit':audit,'retrieval':result.get('retrieval'),
              'persona_synthesis':result.get('persona_synthesis'),'generation_metrics':result.get('generation_metrics',{}),'errors':errors,'passed':not errors}
    path = Path(args.output)
    if not path.is_absolute():path = ROOT/path
    path.write_text(json.dumps(report,indent=2)+'\n')
    print(f'Check {"PASS" if not errors else "FAIL"}: {path}',flush=True)
    return 0 if not errors else 1

if __name__=='__main__':
    raise SystemExit(main())

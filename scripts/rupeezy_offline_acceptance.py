"""Reproducible offline regression gate. Does not authenticate or arm a broker."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]


def source_digest(root):
    digest=hashlib.sha256()
    for directory in ('nifty_strategy','scripts','tests','config'):
        for path in sorted((root/directory).rglob('*')):
            if path.is_file() and path.suffix in {'.py','.js','.cjs','.json'} and '__pycache__' not in path.parts:
                if path.is_symlink():raise ValueError('Source symlink refused')
                digest.update(str(path.relative_to(root)).encode())
                digest.update(b'\0'+hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def summarize(xml_path,returncode,before,after):
    cases=list(ET.parse(xml_path).getroot().iter('testcase'))
    failed=sum(c.find('failure') is not None or c.find('error') is not None for c in cases)
    skipped=sum(c.find('skipped') is not None for c in cases)
    passed=len(cases)-failed-skipped
    success=returncode==0 and passed>0 and not failed and not skipped and before==after
    return dict(status='offline_tests_passed_live_acceptance_pending' if success else 'offline_acceptance_failed',
        tests=len(cases),passed=passed,failed=failed,skipped=skipped,source_sha256=after,
        source_unchanged=before==after,broker_mutations_sent=0,live_ready=False,
        remaining_evidence=['current_full_universe_coverage_and_instrument_units',
            'reconciled_current_opening_cash_debt_inventory',
            'market_hours_stream_latency_and_signal_timing',
            'user_executed_protective_order_trigger_cancel_and_recovery'])


def main():
    os.umask(0o077)
    out=ROOT/'runtime/rupeezy/offline-acceptance'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True,mode=0o700)
    before=source_digest(ROOT)
    with (out/'pytest.log').open('w') as log:
        process=subprocess.run([sys.executable,'-m','pytest','tests','-q','--tb=short',
            '--junitxml='+str(out/'junit.xml')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
            umask=0o022)
    # Tests exercise refusal of ordinary, non-private files under a normal umask.
    # Their report remains private inside the owner-only artifact directory.
    if (out/'junit.xml').exists():(out/'junit.xml').chmod(0o600)
    if not (out/'junit.xml').exists():
        report=dict(status='offline_test_runner_failed',live_ready=False,broker_mutations_sent=0)
    else:
        report=summarize(out/'junit.xml',process.returncode,before,source_digest(ROOT))
    report['as_of']=datetime.now(timezone.utc).isoformat()
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(**report,report=str(out/'summary.json')),indent=2))
    return 0 if report['status']=='offline_tests_passed_live_acceptance_pending' else 2


if __name__=='__main__':raise SystemExit(main())

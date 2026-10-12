"""Delete only allowlisted source prices already incorporated in the canonical archive."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.canonical import ROOT, dataset_id, require_dataset

SOURCE_ROOTS = (
    'data/fyers/candles',
    'data/fyers/history-gapfill-2021-2026',
    'data/fyers/stretch-repair-2026-10-05',
    'data/etf/hybrid-yahoo-fyers-2026-10-05',
)
ARCHIVE_MOVES = (
    ('data/indianmarkets', 'indianmarkets'),
    ('data/external/indianmarkets_sample', 'indianmarkets-original-samples'),
    ('data/external/sleep-strangle-reference-aug2026', 'derivatives-risk-aug2026'),
)


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def physical(path):
    return path.is_file() and path.absolute() == path.resolve()


def plan(root=ROOT):
    root = root.resolve()
    canonical = root/'data/canonical'
    manifest = require_dataset(canonical)
    validation = json.loads((canonical/'validation.json').read_text())
    if validation.get('errors') != []:
        raise ValueError('Canonical validation must pass before removing source prices')
    inputs = {}
    rejected_inputs = set()
    # Verify every retained catalogued file before any source is deleted.
    for relative, record in manifest['files'].items():
        target = canonical/relative
        if not target.resolve().is_relative_to(canonical) or not physical(target):
            raise ValueError(f'Unsafe or missing canonical file: {relative}')
        if sha(target) != record['sha256']:
            raise ValueError(f'Canonical hash mismatch: {relative}')
        if any(d.get('decision', '').startswith('rejected') for d in record.get('decisions', [])):
            rejected_inputs.update(record.get('inputs', {}))
            continue
        for source, expected in record.get('inputs', {}).items():
            if source in inputs and inputs[source] != expected:
                raise ValueError(f'Conflicting provenance hashes: {source}')
            inputs[source] = expected
    selected = []
    for source_root in SOURCE_ROOTS:
        folder = root/source_root
        if folder.absolute() != folder.resolve():
            raise ValueError(f'Symlinked source root: {folder}')
        for path in sorted(folder.rglob('*')):
            if path.suffix not in ('.parquet', '.csv') or not physical(path):
                continue
            expected = inputs.get(str(path))
            if expected is None or str(path) in rejected_inputs:
                continue
            if sha(path) != expected:
                raise ValueError(f'Source changed after consolidation: {path}')
            stat = path.stat()
            selected.append(dict(path=str(path), source_root=source_root, sha256=expected,
                bytes=stat.st_size, mtime_ns=stat.st_mtime_ns, inode=stat.st_ino))
    return selected, dataset_id(canonical)


def execute(records, root=ROOT):
    allowed = tuple(root.resolve()/p for p in SOURCE_ROOTS)
    for record in records:
        path = Path(record['path'])
        if not any(path.is_relative_to(p) for p in allowed) or not physical(path):
            raise ValueError(f'Unsafe deletion target: {path}')
        stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns, stat.st_ino) != (record['bytes'], record['mtime_ns'], record['inode']):
            raise ValueError(f'Source changed during cleanup: {path}')
    deleted = []
    for record in records:
        path = Path(record['path'])
        path.unlink()
        deleted.append(record)
    for source_root in allowed:
        for folder in sorted(source_root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            if folder.is_dir() and not folder.is_symlink():
                try:
                    folder.rmdir()
                except OSError:
                    pass
    return deleted


def relocate_archives(root=ROOT):
    root = root.resolve()
    identifier = dataset_id(root/'data/canonical')
    archive = root/'data/canonical/archives'
    moves, inventory = [], {}
    for original, name in ARCHIVE_MOVES:
        source, destination = root/original, archive/name
        if not source.exists():
            continue
        if source.absolute() != source.resolve() or destination.exists():
            raise ValueError(f'Unsafe or occupied archive relocation: {source}')
        for path in sorted(source.rglob('*')):
            if path.is_symlink():
                raise ValueError(f'Archive must be entirely local: {path}')
            if path.is_file():
                relative = str(Path(name)/path.relative_to(source))
                inventory[relative] = dict(sha256=sha(path), bytes=path.stat().st_size)
        moves.append(dict(source=str(source), destination=str(destination)))
    archive.mkdir(parents=True, exist_ok=True)
    manifest = archive/'manifest.json'
    if manifest.exists():
        raise ValueError('Archive relocation catalog already exists; preserve existing inventory')
    record = dict(status='relocating', canonical_dataset_id=identifier, moves=moves,
        files=inventory, role='Legacy and risk evidence only; not auto-selected backtest prices')
    manifest.write_text(json.dumps(record, indent=2))
    for move in moves:
        Path(move['source']).rename(move['destination'])
    for relative, meta in inventory.items():
        path = archive/relative
        if not physical(path) or sha(path) != meta['sha256']:
            raise ValueError(f'Relocated archive verification failed: {relative}')
    if dataset_id(root/'data/canonical') != identifier:
        raise ValueError('Validated canonical price catalog changed during relocation')
    record['status'] = 'complete'
    manifest.write_text(json.dumps(record, indent=2))
    print(json.dumps(dict(status='complete', moved_directories=len(moves),
        verified_files=len(inventory), bytes=sum(r['bytes'] for r in inventory.values()),
        location=str(archive), canonical_dataset_id_unchanged=True), indent=2), flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true', help='Default is a verified dry run')
    parser.add_argument('--relocate-archives', action='store_true', help='Move retained local GitHub/risk archives under canonical/archives; no deletion')
    parser.add_argument('--out', type=Path, default=ROOT/'reports/data-cleanup-2026-10-07')
    args = parser.parse_args()
    if args.relocate_archives:
        if args.execute:
            parser.error('Relocation and deletion must run separately')
        relocate_archives()
        return
    print('Verifying retained archive and allowlisted source hashes...', flush=True)
    free_before = shutil.disk_usage(ROOT).free
    records, identifier = plan()
    counts = {}
    for r in records:
        group = counts.setdefault(r['source_root'], dict(files=0, bytes=0))
        group['files'] += 1
        group['bytes'] += r['bytes']
    summary = dict(status='verified_dry_run', dataset_id=identifier,
        files=len(records), logical_bytes=sum(r['bytes'] for r in records), groups=counts,
        free_before_bytes=free_before,
        retained='Canonical archive, unincorporated sources, credentials, universes, reports, all unique derivatives and GitHub data',
        consequence='Legacy raw-source reconstruction needs downloads again; canonical reads are independent')
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out/'files.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['path', 'source_root', 'sha256', 'bytes', 'mtime_ns', 'inode'])
        writer.writeheader()
        writer.writerows(records)
    report = args.out/'summary.json'
    report.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)
    if args.execute:
        if dataset_id() != identifier:
            raise ValueError('Archive changed during cleanup preparation')
        summary['status'] = 'deleting'
        report.write_text(json.dumps(summary, indent=2))
        execute(records)
        summary.update(status='complete', free_after_bytes=shutil.disk_usage(ROOT).free)
        report.write_text(json.dumps(summary, indent=2))
        print(f'Deleted {len(records):,} consolidated source files; free {summary["free_after_bytes"]/1024**3:.2f} GiB', flush=True)


if __name__ == '__main__':
    main()

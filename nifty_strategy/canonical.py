"""Local, versioned-by-manifest backtest data. No automatic provider fallback."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/canonical'
STOCK_MINUTES = DATA / 'stocks/minute'
ETF_MINUTES = DATA / 'etfs/minute'
ETF_DAILY = DATA / 'etfs/daily'
UNIVERSE = DATA / 'reference/universe.csv'
QUARTERS = DATA / 'fundamentals/screener_historical_quarters.csv'


@lru_cache(maxsize=8)
def _manifest(path, modified, size):
    return json.loads(Path(path).read_text())


def require_dataset(root=DATA):
    root = Path(root)
    path = root / 'manifest.json'
    if not path.exists():
        raise ValueError('Canonical dataset absent; run scripts/build_canonical_data.py. No provider fallback.')
    stat = path.stat()
    record = _manifest(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if record.get('status') != 'complete':
        raise ValueError('Canonical dataset build incomplete. No provider fallback.')
    return record


def dataset_id(root=DATA):
    require_dataset(root)
    return hashlib.sha256((Path(root) / 'manifest.json').read_bytes()).hexdigest()


def require_current_cache(source, root=DATA):
    source = Path(source)
    path = source/'preparation-config.json'
    if not path.exists() or json.loads(path.read_text()).get('canonical_dataset_id') != dataset_id(root):
        raise ValueError('Legacy cached prices are not from the current canonical dataset; rebuild with scripts/backtest_qa_stretch.py')


def validate_canonical_files(root, symbol, paths):
    """Only canonical paths invoke manifest enforcement; explicit legacy reads remain reproducible."""
    root = Path(root).resolve()
    if root.name != 'minute' or root.parent.name not in ('stocks', 'etfs'):
        return
    dataset = root.parent.parent
    manifest = require_dataset(dataset)
    for path in paths:
        key = str(Path(path).resolve().relative_to(dataset))
        expected = manifest['files'].get(key, {}).get('sha256')
        if not expected or hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Canonical price file changed or is not catalogued: {symbol}')

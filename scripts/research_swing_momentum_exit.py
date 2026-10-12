"""Keep a completed swing run's entries/account; add an hourly momentum-fade exit."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import Config
from nifty_strategy.momentum_exit import MomentumExitSettings, overlay_rows, weakening_features
from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
from nifty_strategy.strategy import OHLCV, TZ, resample_closed
from nifty_strategy.support_resistance import SRSettings
from scripts.research_sr_exits import load_level_book, prepared_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    baseline = Path(args.baseline).resolve()
    prior = json.loads((baseline/'metadata.json').read_text())
    source = Path(prior['reused_prepared_from'])
    cache = json.loads((source/'metadata.json').read_text())
    if prior['status'] != 'complete' or cache['status'] != 'complete':
        parser.error('Baseline and prepared source must be complete')
    cfg, settings = Config(**prior['config']), SRSettings(**prior['settings'])
    screen = cfg.fundamental_screen
    old_summary = json.loads((baseline/screen/'support_only/summary.json').read_text())
    if prepared_config(cfg) != prepared_config(Config(**cache['config'])):
        parser.error('Cached entry configuration differs from baseline')
    if asdict(settings) != cache['settings']:
        parser.error('Cached zone settings differ from baseline')
    if prior['policies'] != [asdict(ExitPolicy('support_only', support_exit=True))]:
        parser.error('This experiment requires the support-only baseline')
    raw_dir = source/'execution'/screen
    start = pd.Timestamp(prior['arguments']['start'], tz=TZ)
    end = pd.Timestamp(prior['arguments']['end'], tz=TZ)+pd.Timedelta(days=1)
    warmup = start-pd.Timedelta(days=550)
    rules = MomentumExitSettings()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    sources = [Path(__file__).resolve(), root/'nifty_strategy/momentum_exit.py',
               root/'nifty_strategy/sr_backtest.py', root/'nifty_strategy/indicators.py',
               root/'nifty_strategy/strategy.py', root/'scripts/research_sr_exits.py']
    metadata = dict(status='running', baseline=str(baseline), raw_preparation=str(source),
                    config=asdict(cfg), settings=asdict(settings), momentum_exit=asdict(rules),
                    mtf=old_summary.get('mtf'), included_symbols=prior['included_symbols'],
                    arguments=vars(args), baseline_summary=old_summary,
                    baseline_metadata_sha256=hashlib.sha256((baseline/'metadata.json').read_bytes()).hexdigest(),
                    cache_metadata_sha256=hashlib.sha256((source/'metadata.json').read_bytes()).hexdigest(),
                    source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                    caveats=prior['caveats']+[
                        'Cached technical entries and fundamental veto are preserved, with no new momentum entry gate.',
                        'Only additional exit: completed hourly close below EMA10 with negative MACD histogram falling twice.',
                        'Session-anchored hourly bars include the final complete 15-minute session bin, matching the existing convention.',
                        'Momentum exits use the next observed open, after at least 60 elapsed minutes in the position.',
                        'Entry opportunity flags remain identical, but changed exits can change actual accepted entries and sizes.',
                        'Source candles and decisions are pinned cached inputs, not a refreshed reconstruction of fundamentals.',
                        'Existing assumed MTF charges, margin checks, eligibility and liquidity limitations remain unchanged.',
                    ])
    (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    began = time.monotonic()
    streams, books, ledgers = {}, {}, []
    for number, symbol in enumerate(prior['included_symbols'], 1):
        path = raw_dir/f'{symbol}.parquet'
        frame = pq.read_table(path, columns=['timestamp', *OHLCV],
                              filters=[('timestamp', '>=', warmup.to_pydatetime()),
                                       ('timestamp', '<', end.to_pydatetime())]).to_pandas().set_index('timestamp').sort_index()
        features = weakening_features(resample_closed(frame, rules.bar_minutes), rules)
        streams[symbol] = overlay_rows(path, features, start, end)
        books[symbol] = load_level_book(source/f'levels-{symbol}.csv')
        audit = features.loc[features.index >= start, ['close', 'exit_ema', 'macd', 'macd_signal',
                                                     'macd_histogram', 'momentum_fade']].reset_index()
        audit['symbol'] = symbol
        ledgers.append(audit)
        if number % 50 == 0:
            print(f'Momentum-exit features {number}/{len(prior["included_symbols"])}; {(time.monotonic()-began)/60:.1f} minutes', flush=True)
    pd.concat(ledgers, ignore_index=True).to_parquet(out/'hourly_momentum.parquet', index=False)
    del ledgers
    summary, trades, equity, fills, decisions = simulate_sr(
        streams, books, cfg, settings, ExitPolicy('support_only_momentum_fade', support_exit=True),
        mtf=old_summary.get('mtf'), momentum_exit=dict(min_hold_minutes=rules.min_hold_minutes),
        progress=lambda message: print(message, flush=True))
    (out/'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False))
    for name, data in [('trades', trades), ('equity', equity), ('fills', fills), ('decisions', decisions)]:
        data.to_csv(out/f'{name}.csv', index=False)
    pd.DataFrame([old_summary, summary]).to_csv(out/'comparison.csv', index=False)
    metadata.update(status='complete', elapsed_seconds=time.monotonic()-began)
    (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    print(f"Return {summary['total_return']:.2%}; drawdown {summary['max_drawdown_minute_marks']:.2%}; interest {summary.get('interest_paid', 0):.2f}; trades {summary['trades']}", flush=True)
    print(f'Results: {out.resolve()}/comparison.csv', flush=True)


if __name__ == '__main__':
    main()

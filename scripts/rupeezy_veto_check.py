"""Try the quarterly results check on every saved paper trading stock. Read-only; no broker requests.

Uses the runner's own check. Shows which stocks it would block and why, and lists those
blocked only by gaps in the price history or a jump in its price scale.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
from nifty_strategy.config import load_config
from nifty_strategy.fundamental_screen import apply_screen, daily_highs, load_quarters, price_scale_starts

JUMP = .18  # A larger close-to-close move is a possible split or price-scale fault.


def verdict(minutes, rows, config, least):
    last = pd.DataFrame(dict(close=[float(minutes.close.iloc[-1])], buy=[True]), index=minutes.index[-1:])
    row = apply_screen(last, minutes, rows, config.fundamental_screen,
        max_age_days=config.fundamental_max_age_days, reference_minutes=least).iloc[0]
    discount = row.entry_discount_from_high
    if row.entry_fundamental_status == 'skipped_missing':
        return 'allowed_no_results', None
    passed = apply_screen(last, minutes, rows, 'profit_growth', max_age_days=config.fundamental_max_age_days).iloc[0]
    if not passed.entry_fundamental_ok:
        return 'blocked_results', None if pd.isna(discount) else float(discount)
    if pd.isna(discount):
        return 'blocked_no_price_reference', None
    return ('allowed' if row.entry_fundamental_ok else 'blocked_discount_range'), float(discount)


def check(symbol, path, rows, config, since):
    minutes = pd.read_parquet(path, columns=['high', 'low', 'close'])
    minutes = minutes.loc[since:] if since is not None else minutes
    result = dict(symbol=symbol, last=str(minutes.index[-1]))
    for name, least in (('strict', None), ('runner', 300)):
        if least is None:  # The full-session rule resamples whole candles.
            whole = pd.read_parquet(path)
            result[name], result[name+'_discount'] = verdict(whole, rows, config, None)
        else:
            result[name], result[name+'_discount'] = verdict(minutes, rows, config, least)
    highs = daily_highs(minutes, 300).iloc[-252:]
    result.update(days=len(highs), full_days=len(daily_highs(minutes, 375)))
    if len(highs):
        result.update(window_start=str(highs.index[0].date()), high=float(highs.max()), high_day=str(highs.idxmax().date()))
        closes = minutes.close.groupby(minutes.index.tz_convert('Asia/Kolkata').normalize()).last().loc[highs.index[0]:]
        moves = (closes/closes.shift()-1).dropna()
        jumps = moves[moves.abs() > JUMP]
        result['jumps'] = {str(d.date()): round(float(v), 3) for d, v in jumps.items()}
        # Only a jump after the high can put today's price and that high on different scales.
        result['high_in_doubt'] = bool(any(d > highs.idxmax() for d in jumps.index))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True, help='folder with the saved stock candles')
    parser.add_argument('--quarters', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    production = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    config, quarters = load_config(ROOT/production['signal_config']), load_quarters(args.quarters)
    starts = price_scale_starts(ROOT/'config/price-scale-starts.json')
    by_symbol = dict(tuple(quarters.groupby('symbol')))
    results = []
    for path in sorted(args.cache.glob('*.parquet')):
        try:
            results.append(check(path.stem, path, by_symbol.get(path.stem, quarters.iloc[:0]), config, starts.get(path.stem)))
        except Exception as exc:
            results.append(dict(symbol=path.stem, strict='error', runner='error', error=f'{type(exc).__name__}: {exc}'))
    args.output.write_text(json.dumps(results, indent=1))
    print('stocks:', len(results))
    for name in ('strict', 'runner'):
        print(name, dict(Counter(r[name] for r in results)))
    pick = lambda test: [r['symbol'] for r in results if test(r)]
    print('no price reference in the runner:', {r['symbol']: r['days'] for r in results if r['runner'] == 'blocked_no_price_reference'})
    print('discount verdict rests on a doubtful high:', {r['symbol']: [r['runner'], r['runner_discount'], r['high_day'], r['jumps']]
        for r in results if r.get('high_in_doubt') and r['runner'] in ('allowed', 'blocked_discount_range')})
    print('errors:', {r['symbol']: r['error'] for r in results if r['runner'] == 'error'})
    print('allowed:', pick(lambda r: r['runner'] == 'allowed'))
    print('allowed without results:', pick(lambda r: r['runner'] == 'allowed_no_results'))


if __name__ == '__main__':
    main()

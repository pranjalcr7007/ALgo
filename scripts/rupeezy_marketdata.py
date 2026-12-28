"""Source-isolated read-only Rupeezy feed/history collector. Never places orders."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings
from nifty_strategy.rupeezy_marketdata import (cash_instruments, collect_live, download_history,
    audit_history, ensure_space, write_json, IST)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['plan', 'history', 'live', 'derivative-probe', 'qa'])
    p.add_argument('--credentials-file', type=Path, default=Path('runtime/rupeezy/login.local.json'))
    p.add_argument('--session-file', type=Path, default=Path('runtime/rupeezy/session.local.json'))
    p.add_argument('--refresh-session', action='store_true', help='Exchange a fresh callback and replace the saved session')
    p.add_argument('--master', type=Path, default=Path('data/external/rupeezy-2026-10-07/master.csv'))
    p.add_argument('--universe', type=Path, default=Path('data/fyers/universe.csv'))
    p.add_argument('--etf-directory', type=Path, default=Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network'))
    p.add_argument('--out', type=Path, default=Path('/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill'))
    p.add_argument('--start', default='2023-05-01')
    p.add_argument('--end', default='2026-08-31')
    p.add_argument('--symbols', help='Optional comma-separated stock/ETF symbols')
    p.add_argument('--contract-catalog', type=Path, help='Historical derivative CSV with verified Rupeezy ticker, optionally expiry_date and first_available_date')
    p.add_argument('--max-requests', type=int, default=20)
    p.add_argument('--window-months', type=int, default=1, choices=range(1, 13), metavar='1-12',
        help='Months per history request; 12 worked on 28 December 2026, 40 returned HTTP 500')
    p.add_argument('--retry-failed', action='store_true')
    p.add_argument('--duration', type=int, default=60)
    args = p.parse_args()
    if args.max_requests < 1 or args.duration < 1:
        p.error('Request budget and duration must be positive')
    ensure_space(args.out)
    if args.mode == 'qa':
        print(audit_history(args.out))
        return 0
    master = pd.read_csv(args.master, low_memory=False)
    instruments, gaps = cash_instruments(master, pd.read_csv(args.universe), args.etf_directory)
    if args.symbols:
        wanted = set(args.symbols.split(','))
        instruments = instruments.loc[instruments.symbol.isin(wanted)]
        if wanted - set(instruments.symbol):
            raise BrokerCheckError('requested_symbol_missing_from_verified_mapping')
    if args.contract_catalog:
        if args.mode == 'live':
            raise BrokerCheckError('historical_derivatives_not_requested_for_live_feed')
        catalog = pd.read_csv(args.contract_catalog)
        if 'ticker' not in catalog or catalog.ticker.isna().any() or catalog.ticker.duplicated().any():
            raise BrokerCheckError('contract_catalog_invalid')
        instruments = pd.concat([instruments, catalog.assign(kind='derivative')], ignore_index=True).drop_duplicates('ticker')
    label = pd.Timestamp.now(tz=IST).strftime('%Y%m%d-%H%M%S-%f')
    run_directory = args.out / 'runs' / f'{args.mode}-{label}'
    run_directory.mkdir(parents=True, exist_ok=False)
    instruments.to_csv(run_directory / 'selected-instruments.csv', index=False)
    plan = dict(source='rupeezy_only', stocks=int(instruments.kind.eq('stock').sum()),
        etfs=int(instruments.kind.eq('etf').sum()), derivatives=int(instruments.kind.eq('derivative').sum()),
        start=args.start, end=args.end, resolution='1 minute', mapping_gaps=gaps,
        historical_derivative_catalog_complete=False,
        derivative_warning='Current master is not an expired-contract catalog. No old broker tokens inferred or reused.',
        orders_sent=0, source_mixing=False)
    write_json(run_directory / 'plan.json', plan)
    if args.mode == 'plan':
        instruments.to_csv(args.out / 'selected-instruments.csv', index=False)
        write_json(args.out / 'plan.json', plan)
        print(plan)
        return 0
    app, secret, auth = load_settings(args.credentials_file)
    client = RupeezyReadOnly(secret)
    try:
        if args.session_file.exists() and not args.refresh_session:
            print(client.restore_session(args.session_file, app))
        else:
            print(client.authenticate(app, auth))
            client.save_session(args.session_file)
            print('Saved private session; no credentials in reports.')
        if args.mode == 'history':
            result = download_history(client, instruments, args.out, args.start, args.end,
                args.max_requests, args.retry_failed, args.window_months)
        elif args.mode == 'derivative-probe':
            # These expired names are candidates from existing FYERS files, not
            # verified Rupeezy historical identifiers or old token mappings.
            expired = ['NSE:NIFTY26AUG25550PE', 'NSE:NIFTY2680425550PE',
                       'BSE:SENSEX26AUG82200CE', 'NSE:NIFTY26AUGFUT']
            active = master.loc[(master.instrument_name.eq('FUTIDX'))
                & master.symbol.isin(['NIFTY', 'BANKNIFTY']) & master.exchange.eq('NSE_FO')]
            candidates = list(dict.fromkeys(expired + active.ticker.tolist()))
            frame = pd.DataFrame(dict(ticker=candidates, kind='derivative'))
            result = download_history(client, frame, args.out / 'derivative-probe',
                '2026-08-01', '2026-08-31', len(candidates), args.retry_failed)
            result['interpretation'] = 'A no_data result does not certify expired contracts unavailable. Historical identifiers/catalog still unverified.'
            write_json(args.out / 'derivative-probe' / 'capability-summary.json', result)
        else:
            result = collect_live(client, instruments, args.out / 'live' / label,
                args.duration, args.out / 'sdk-cache' / 'master.csv')
        write_json(run_directory / 'result.json', result)
        print(result)
        return 0
    finally:
        client.close()


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except BrokerCheckError as e:
        raise SystemExit(f'Read-only collection stopped: {e}. No orders sent.') from None
    except KeyboardInterrupt:
        raise SystemExit('Collection interrupted; completed chunks retained. No orders sent.') from None
    except Exception:
        raise SystemExit('Collection failed; inspect data paths/configuration. Broker details suppressed; no orders sent.') from None

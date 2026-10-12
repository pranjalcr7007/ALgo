"""Check real account access and margin calculators; cannot place broker orders."""
import argparse
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.rupeezy_readonly import (
    BrokerCheckError, RupeezyReadOnly, load_settings, margin_payload, numeric_fields,
)


def private_json(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials-file', type=Path, default=Path('runtime/rupeezy/login.local.json'))
    parser.add_argument('--session-file', type=Path, default=Path('runtime/rupeezy/session.local.json'))
    parser.add_argument('--refresh-session', action='store_true', help='Exchange a fresh callback and save the authorized reusable session')
    parser.add_argument('--universe', type=Path, default=Path('data/canonical/reference/universe.csv'))
    parser.add_argument('--symbols', nargs='+', default=['RELIANCE', 'HDFCBANK', 'NIFTYBEES', 'BANKBEES', 'GOLDBEES'])
    args = parser.parse_args()
    now = datetime.now(ZoneInfo('Asia/Kolkata'))
    out = Path('runtime/rupeezy/preflight') / now.strftime('%Y%m%d-%H%M%S-%f')
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    out.chmod(0o700)
    summary = dict(as_of=now.isoformat(), status='incomplete', live_enabled=False,
        orders_sent=0, access_token_persisted=False, checks={}, caveats=[
            'Connectivity only: no live signal engine or order execution was enabled.',
            'Margin estimates are snapshots, not order acceptance, reserved margin or confirmed MTF financing terms.',
            'Current quote timestamps and account-specific tariff/interest remain to be reconciled.',
            'No bank-account details were fetched; private reports contain only selected balance fields and counts.'])
    client = None
    try:
        print('Downloading current public instrument master', flush=True)
        response = requests.get('https://static.rupeezy.in/master.csv', timeout=45, allow_redirects=False)
        response.raise_for_status()
        master = pd.read_csv(io.StringIO(response.text), dtype=str)
        required = {'exchange', 'token', 'symbol', 'tick', 'lot_size', 'series', 'instrument_name', 'isin_code', 'eligibility'}
        if not required.issubset(master.columns):
            raise BrokerCheckError('instrument_master_schema_mismatch')
        summary['checks']['instruments'] = dict(status='ok', rows=len(master),
            sha256=hashlib.sha256(response.content).hexdigest(), columns=list(master.columns))
        equities = master.loc[master.exchange.eq('NSE_EQ') & master.series.eq('EQ')
            & master.instrument_name.eq('EQUITIES')].copy()
        universe = pd.read_csv(args.universe)
        mapped = universe.assign(rupeezy_match_count=universe.symbol.map(equities.symbol.value_counts()).fillna(0).astype(int))
        unique_equities = equities.loc[~equities.symbol.duplicated(keep=False)].set_index('symbol')
        for field in ['eligibility', 'asm_gsm_stage', 'isin_code']:
            if field in unique_equities:
                mapped['rupeezy_' + field] = mapped.symbol.map(unique_equities[field])
        if 'rupeezy_isin_code' in mapped:
            mapped['isin_matches'] = mapped['isin'].eq(mapped.rupeezy_isin_code)
        mapping_path = out / 'stock-instrument-mapping.csv'
        mapped.to_csv(mapping_path, index=False)
        mapping_path.chmod(0o600)
        summary['checks']['stock_mapping'] = dict(universe_rows=len(mapped),
            unique_matches=int(mapped.rupeezy_match_count.eq(1).sum()),
            missing=int(mapped.rupeezy_match_count.eq(0).sum()),
            ambiguous=int(mapped.rupeezy_match_count.gt(1).sum()))
        if 'isin_matches' in mapped:
            summary['checks']['stock_mapping']['verified_isin_matches'] = int(
                (mapped.rupeezy_match_count.eq(1) & mapped.isin_matches).sum())
        public_path = Path('data/external') / ('rupeezy-' + now.strftime('%Y-%m-%d'))
        public_path.mkdir(parents=True, exist_ok=True)
        (public_path / 'master.csv').write_bytes(response.content)
        print('Checking session and account identity', flush=True)
        app, secret, auth = load_settings(args.credentials_file)
        client = RupeezyReadOnly(secret)
        if args.session_file.exists() and not args.refresh_session:
            identity = client.restore_session(args.session_file, app)
        else:
            identity = client.authenticate(app, auth)
            if args.refresh_session:
                client.save_session(args.session_file)
                summary['access_token_persisted'] = True
        summary['checks']['authentication'] = dict(status='ok', **identity)
        del secret, auth
        for name, path in [('funds', '/user/funds'), ('holdings', '/trading/portfolio/holdings'),
                           ('positions', '/trading/portfolio/positions'), ('brokerage', '/user/profile/brokerage'),
                           ('orders', '/trading/orders')]:
            print('Checking ' + name, flush=True)
            try:
                body = client.request('GET', path)
                data = body.get('data', body)
                if name == 'funds':
                    if not isinstance(data, dict) or 'nse' not in data:
                        raise BrokerCheckError('funds_schema_mismatch')
                    result = numeric_fields(data['nse'], ['deposit', 'funds_transferred', 'collateral',
                        'net_available', 'withdrawable_balance', 'total_trading_power', 'total_utilization'])
                    if 'net_available' not in result or 'deposit' not in result:
                        raise BrokerCheckError('required_fund_fields_missing')
                    summary['checks'][name] = dict(status='ok', nse=result)
                elif name == 'holdings':
                    if not isinstance(data, list):
                        raise BrokerCheckError('holdings_schema_mismatch')
                    summary['checks'][name] = dict(status='ok', records=len(data))
                elif name == 'positions':
                    if not isinstance(data, dict) or not isinstance(data.get('net'), list):
                        raise BrokerCheckError('positions_schema_mismatch')
                    if any(not isinstance(r, dict) or isinstance(r.get('quantity'), bool)
                           or not isinstance(r.get('quantity'), (int, float))
                           or not pd.notna(r.get('quantity')) for r in data['net']):
                        raise BrokerCheckError('position_quantities_not_verified')
                    summary['checks'][name] = dict(status='ok', net_records=len(data['net']),
                        open_records=sum(isinstance(r, dict) and r.get('quantity', 0) != 0 for r in data['net']))
                elif name == 'orders':
                    orders = body.get('orders')
                    if not isinstance(orders, list) or any(not isinstance(r, dict) or not isinstance(r.get('status'), str) for r in orders):
                        raise BrokerCheckError('orderbook_schema_mismatch')
                    terminal = {'COMPLETE', 'COMPLETED', 'EXECUTED', 'CANCELLED', 'CANCELED', 'REJECTED'}
                    summary['checks'][name] = dict(status='ok', records=len(orders),
                        nonterminal_records=sum(r['status'].upper() not in terminal for r in orders))
                else:
                    # Keep only numeric tariff fields; no account/profile identifiers.
                    summary['checks'][name] = dict(status='ok', response_type=type(data).__name__,
                        trader_plan_and_interest_verified=False)
                    def tariffs(value):
                        if isinstance(value, dict):
                            return {k: tariffs(v) for k, v in value.items()
                                if isinstance(v, (dict, list, int, float)) and k.lower() not in {'token', 'user_id', 'client_id'}}
                        if isinstance(value, list):
                            return [tariffs(v) for v in value if isinstance(v, (dict, int, float))]
                        return value if not isinstance(value, bool) else None
                    private_json(out / 'numeric-brokerage-fields.json', tariffs(data))
            except BrokerCheckError as exc:
                summary['checks'][name] = dict(status='failed', reason=str(exc))
        print('Checking sample instruments, quotes and MTF/DELIVERY margin estimates', flush=True)
        samples, rows = {}, []
        for symbol in args.symbols:
            match = equities.loc[equities.symbol.eq(symbol)]
            if len(match) != 1:
                rows.append(dict(symbol=symbol, status='missing_or_ambiguous_instrument'))
            elif 'eligibility' in match and match.eligibility.iloc[0] != '1':
                rows.append(dict(symbol=symbol, status='instrument_not_eligible'))
            else:
                samples[symbol] = match.iloc[0]
        quotes = {}
        if samples:
            # Exchange-token identifiers work without presuming a new ticker schema.
            try:
                quotes = client.request('GET', '/data/quotes', params=[('mode', 'full')] +
                    [('q', 'NSE_EQ-' + row.token) for row in samples.values()]).get('data', {})
                if not isinstance(quotes, dict):
                    raise BrokerCheckError('quotes_schema_mismatch')
                summary['checks']['quotes'] = dict(status='ok', returned=len(quotes))
            except BrokerCheckError as exc:
                summary['checks']['quotes'] = dict(status='failed', reason=str(exc))
                quotes = {}
        for symbol, instrument in samples.items():
            quote = quotes.get('NSE_EQ-' + instrument.token, {})
            price = quote.get('last_trade_price') if isinstance(quote, dict) else None
            if not isinstance(price, (int, float)) or price <= 0:
                rows.append(dict(symbol=symbol, status='no_valid_quote'))
                continue
            for product in ('DELIVERY', 'MTF'):
                record = dict(symbol=symbol, product=product, quote_price=price,
                    last_trade_time=quote.get('last_trade_time'), last_update_time=quote.get('last_update_time'))
                try:
                    payload = margin_payload(int(instrument.token), price, product, float(instrument.tick))
                    body = client.request('POST', '/margins/order', payload=payload)
                    values = numeric_fields(body.get('data', body), ['initial_margin', 'required_margin'])
                    if not values:
                        raise BrokerCheckError('margin_schema_mismatch')
                    if values.get('required_margin', values.get('initial_margin', 0)) <= 0:
                        raise BrokerCheckError('nonpositive_margin_estimate')
                    record.update(status='ok', estimate_price=payload['price'], quantity=1,
                        raw_master_tick=float(instrument.tick),
                        tick_unit_verified=False, **values)
                except (BrokerCheckError, ValueError) as exc:
                    record.update(status='failed', reason=str(exc) if isinstance(exc, BrokerCheckError) else 'invalid_instrument_numbers')
                rows.append(record)
        private_json(out / 'margin-estimates.json', rows)
        summary['checks']['sample_margins'] = dict(status='ok' if rows and all(r['status'] == 'ok' for r in rows) else 'incomplete', samples=list(samples),
            successful=sum(r['status'] == 'ok' for r in rows), failed_or_skipped=sum(r['status'] != 'ok' for r in rows))
        summary['status'] = 'read_only_checks_complete_with_gaps' if any(
            v.get('status') == 'failed' for v in summary['checks'].values()) or any(r['status'] != 'ok' for r in rows) else 'read_only_checks_complete'
    except BrokerCheckError as exc:
        summary['status'] = 'blocked'
        summary['blocking_reason'] = str(exc)
    except (requests.RequestException, ValueError, OSError, KeyError, TypeError):
        summary['status'] = 'blocked'
        summary['blocking_reason'] = 'network_local_file_or_schema_error'
    finally:
        if client:
            client.close()
        private_json(out / 'summary.json', summary)
    print(json.dumps(summary, indent=2))
    print('Private report:', out.resolve())
    return 1 if summary['status'] == 'blocked' else 0


if __name__ == '__main__':
    raise SystemExit(main())

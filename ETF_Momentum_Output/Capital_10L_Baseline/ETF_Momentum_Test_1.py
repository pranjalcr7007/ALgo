"""C54 monthly momentum rotation. Cache-first FYERS data; no broker orders.

Run: python ETF_Momentum_Test_1.py
FYERS credentials: existing data/fyers/auth.json, or FYERS_APP_ID and
FYERS_ACCESS_TOKEN environment variables. Downloaded daily candles live in
 data/fyers/etf_momentum_daily. Existing minute caches are read, never modified.
The approved interpretations use exact trading-day lookbacks, cash-limited
integer purchases and the standard monthly-excess Sortino numerator.
"""
import subprocess, sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from pathlib import Path
import webbrowser
OUTPUT_DIR = Path(__file__).resolve().parent / "ETF_Momentum_Output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
EXCEL_PATH = OUTPUT_DIR / "ETF_Momentum_Test_1_Results.xlsx"
HTML_PATH = OUTPUT_DIR / "ETF_Momentum_Test_1_Report.html"
# The cheap skip check precedes dependency installation and every download.
if __name__ == '__main__' and EXCEL_PATH.exists() and HTML_PATH.exists():
    print("Outputs already exist. Skipping backtest.")
    print(EXCEL_PATH)
    print(HTML_PATH)
    launched = webbrowser.open(str(HTML_PATH))
    print("Report launched." if launched else "Browser launch unavailable; open the HTML path above.")
    sys.exit(0)


def _ensure(pkg, import_as=None):
    try:
        __import__(import_as or pkg)
    except ImportError:
        print(f"Installing {pkg}...")
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', pkg, '--quiet'])


for _p, _i in [('yfinance', 'yfinance'), ('pandas', 'pandas'), ('numpy', 'numpy'),
               ('openpyxl', 'openpyxl'), ('plotly', 'plotly'), ('pyarrow', 'pyarrow'),
               ('requests', 'requests')]:
    _ensure(_p, _i)

import warnings
warnings.filterwarnings('ignore')
import math
import os
import json
import time
import html
from urllib.request import urlopen
from urllib.error import URLError
import pandas as pd
import numpy as np
import openpyxl
import requests
from openpyxl.styles import Font, PatternFill, Alignment
import plotly.graph_objects as go
import plotly.offline as pyo
from plotly.subplots import make_subplots

# USER INPUTS — change only these three values for a different run.
START_DATE = "2021-01-01"
END_DATE = "2026-08-31"
INITIAL_CAPITAL = 1_000_000

# Fixed strategy parameters.
N_HOLD = 6
LB = [21, 63, 126, 252]
WEIGHTS = [0.15, 0.40, 0.30, 0.15]
DMA_PERIOD = 200
MIN_HISTORY = 262
SL_PCT = 0.15
TRAIL_PCT = 0.20
LIQUID_RATE = 0.05
RF = 0.06

UNIVERSE = {}
for _category, _symbols in [
    ('Broad_Equity', 'NIFTYBEES JUNIORBEES MID150BEES MIDSELIETF MONIFTY500 HDFCSML250 MOM100'),
    ('Banking_Finance', 'BANKBEES PSUBNKBEES PVTBANIETF FINIETF'),
    ('Sector', 'ITBEES PHARMABEES AUTOBEES CONSUMBEES CONSUMER FMCGIETF CHEMICAL METALIETF OILIETF COMMOIETF INFRAIETF CPSEETF ICICIB22 MOCAPITAL MODEFENCE MOREALTY MOTOUR GROWWPOWER GROWWRAIL GROWWHOSPI'),
    ('Thematic', 'DIVOPPBEES EVINDIA INTERNET MNC SELECTIPO TOP10ADD'),
    ('Factor', 'LOWVOLIETF NV20IETF QUAL30IETF NIFTYQLITY MONQ50 HDFCGROWTH MOM50 MOMENTUM50 MOVALUE'),
    ('International', 'MON100 MAFANG HNGSNGBEES'),
    ('Gold_Silver', 'GOLDBEES SILVERBEES'),
    ('Bonds', 'LTGILTBEES EBBETF0430 GILT5YBEES'),
]:
    UNIVERSE.update({_s: _category for _s in _symbols.split()})
assert len(UNIVERSE) == 54
YFINANCE_SYMBOLS = {s: s + '.NS' for s in UNIVERSE}  # Original identifiers retained.
BENCHMARK_YFINANCE = '^CRSLDX'
BENCHMARK_FYERS = 'NSE:NIFTY500-INDEX'
BASE = Path(__file__).resolve().parent
DAILY_CACHE = BASE / 'data' / 'fyers' / 'etf_momentum_daily'
MINUTE_ROOTS = [BASE / 'data/fyers/candles', BASE / 'data/fyers/ema5-indices']
TRADE_FIELDS = ['trade_id', 'symbol', 'category', 'entry_date', 'exit_date',
                'entry_price', 'exit_price', 'qty', 'cost', 'proceeds', 'pnl_inr',
                'pnl_pct', 'hold_days', 'peak_price', 'exit_reason', 'momentum_score_at_entry']
OPEN_FIELDS = ['symbol', 'category', 'entry_date', 'entry_price', 'current_price',
               'qty', 'cost', 'current_value', 'unrealised_pnl_inr', 'unrealised_pnl%', 'hold_days']
MONTH_FIELDS = ['rebal_date', 'month_label', 'portfolio_value', 'cash', 'n_held',
                'monthly_return%', 'cumulative_return%', 'drawdown%', 'holdings', 'exits', 'entries']
BG = '#0D1B2A'
AMBER = '#FFB547'
GREEN = '#42D6A4'
RED = '#FF6B7A'


class FyersUnavailable(RuntimeError):
    """Infrastructure or authentication failures must not become ETF exclusions."""


class SymbolUnavailable(RuntimeError):
    pass


def credentials():
    app = os.environ.get('FYERS_APP_ID', '').strip()
    token = os.environ.get('FYERS_ACCESS_TOKEN', '').strip()
    token_file = os.environ.get('FYERS_ACCESS_TOKEN_FILE')
    if not token and token_file:
        token = Path(token_file).expanduser().read_text().strip()
    if not app and not token:
        path = BASE / 'data/fyers/auth.json'
        if path.exists():
            saved = json.loads(path.read_text())
            app, token = saved.get('app_id', ''), saved.get('access_token', '')
    if not app or not token:
        raise FyersUnavailable('FYERS credentials missing. Renew data/fyers/auth.json or set FYERS_APP_ID and FYERS_ACCESS_TOKEN locally.')
    return app, token


def fyers_history(provider, start, end):
    app, token = credentials()
    params = dict(symbol=provider, resolution='D', date_format='1',
                  range_from=str(start.date()), range_to=str(end.date()), cont_flag='1')
    for attempt in range(5):
        try:
            response = requests.get('https://api-t1.fyers.in/data/history', params=params,
                                    headers={'Authorization': f'{app}:{token}'}, timeout=45)
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            try:
                result = response.json()
            except ValueError:
                raise FyersUnavailable(f'FYERS returned a non-API response (HTTP {response.status_code}); connection may be blocked.') from None
            if response.status_code in (401, 403):
                raise FyersUnavailable('FYERS API rejected authentication; check the saved login.')
            if response.status_code != 200:
                raise FyersUnavailable(f'FYERS History HTTP {response.status_code}.')
        except requests.RequestException:
            if attempt == 4:
                raise FyersUnavailable('FYERS network request failed after retries.') from None
            time.sleep(2 ** attempt)
            continue
        if not isinstance(result, dict):
            raise FyersUnavailable('Unexpected FYERS response.')
        code = str(result.get('code', ''))
        if code in ('-16', '-17', '-18', '-19'):
            raise FyersUnavailable('FYERS access token is invalid or expired; renew it locally.')
        if code == '429':
            time.sleep(2 ** attempt)
            continue
        if result.get('s') == 'no_data' and result.get('candles') == []:
            return pd.DataFrame(columns=['open', 'high', 'low', 'close', 'volume'],
                                index=pd.DatetimeIndex([], name='date'))
        if result.get('s') != 'ok':
            # Invalid symbol errors are safe to exclude; all other errors abort.
            if code == '-300' or code == '300':
                raise SymbolUnavailable(f'{provider}: FYERS symbol unavailable (code {code}).')
            raise FyersUnavailable(f'FYERS History failed for {provider} (code {code}); no results produced.')
        raw = result.get('candles')
        if not isinstance(raw, list) or any(len(r) != 6 for r in raw):
            raise FyersUnavailable('Unexpected FYERS candle shape.')
        if not raw:
            return pd.DataFrame(columns=['open', 'high', 'low', 'close', 'volume'],
                                index=pd.DatetimeIndex([], name='date'))
        frame = pd.DataFrame(raw, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        dates = pd.to_datetime(frame.pop('timestamp'), unit='s', utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
        frame.index = pd.DatetimeIndex(dates, name='date')
        frame = frame.sort_index().loc[start:end]
        if frame.index.duplicated().any() or not np.isfinite(frame.close).all() or not frame.close.gt(0).all():
            raise FyersUnavailable(f'{provider}: invalid or duplicate daily Close candles.')
        return frame
    raise FyersUnavailable('FYERS rate limited/unavailable after retries.')


def symbol_map():
    DAILY_CACHE.mkdir(parents=True, exist_ok=True)
    path = DAILY_CACHE / 'NSE_CM.csv'
    if not path.exists():
        try:
            with urlopen('https://public.fyers.in/sym_details/NSE_CM.csv', timeout=45) as response:
                payload = response.read()
            temp = path.with_suffix('.tmp')
            temp.write_bytes(payload)
            temp.replace(path)
        except (URLError, TimeoutError):
            raise FyersUnavailable('Cannot download FYERS symbol master.') from None
    frame = pd.read_csv(path, header=None)
    values = set(frame[9].astype(str))
    return {s: f'NSE:{s}-EQ' for s in UNIVERSE if f'NSE:{s}-EQ' in values}


def cached_minutes(symbol, start, end):
    parts = []
    for root in MINUTE_ROOTS:
        for path in sorted((root / symbol).glob('*.parquet')):
            if not (str(start)[:7] <= path.stem <= str(end)[:7]):
                continue
            frame = pd.read_parquet(path)
            raw_stamps = frame['timestamp'] if 'timestamp' in frame else frame.index
            stamps = pd.DatetimeIndex(pd.to_datetime(raw_stamps, utc=True)).tz_convert('Asia/Kolkata')
            frame = frame.copy()
            frame.index = stamps
            frame = frame.sort_index()
            frame = frame.loc[(frame.index.hour * 60 + frame.index.minute >= 555) &
                              (frame.index.hour * 60 + frame.index.minute <= 929)]
            if frame.empty:
                continue
            # Only reuse sessions containing all regular minute starts (09:15–15:29).
            # An incomplete session is fetched as an official daily candle instead.
            frame = frame.loc[~frame.index.duplicated(keep='last')]
            groups = frame.groupby(frame.index.tz_localize(None).normalize())
            daily = groups.agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'})
            counts = groups.size()
            daily = daily.loc[counts.eq(375)]
            parts.append(daily)
    if not parts:
        return pd.DataFrame(columns=['open', 'high', 'low', 'close', 'volume'], index=pd.DatetimeIndex([], name='date'))
    frame = pd.concat(parts).sort_index()
    return frame.loc[~frame.index.duplicated(keep='last')].loc[start:end]


def missing_ranges(dates, blocked=None):
    """Group missing sessions without requesting already cached sessions in between."""
    if not len(dates):
        return []
    dates = pd.DatetimeIndex(dates).sort_values().unique()
    blocked = pd.DatetimeIndex([]) if blocked is None else pd.DatetimeIndex(blocked)
    begin = previous = dates[0]
    ranges = []
    for day in dates[1:]:
        if ((blocked > previous) & (blocked < day)).any() or (day - begin).days >= 365:
            ranges.append((begin, previous))
            begin = day
        previous = day
    ranges.append((begin, previous))
    return ranges


def load_instrument(symbol, provider, start, end, sessions=None):
    dest = DAILY_CACHE / symbol
    dest.mkdir(parents=True, exist_ok=True)
    frame = cached_minutes(symbol, start, end)
    daily_path = dest / 'daily.csv'
    ledger_path = dest / 'requests.json'
    if daily_path.exists():
        saved = pd.read_csv(daily_path, index_col='date', parse_dates=['date'])
        frame = pd.concat([frame, saved])
        frame = frame.loc[~frame.index.duplicated(keep='last')].sort_index()
    ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else []
    # The benchmark establishes actual trading sessions; before that use calendar
    # dates so holidays and special sessions cannot be invented or omitted.
    needed = pd.date_range(start, end) if sessions is None else sessions
    missing = needed.difference(frame.index)
    for record in ledger:
        if record['provider'] == provider:
            missing = missing[(missing < pd.Timestamp(record['start'])) | (missing > pd.Timestamp(record['end']))]
    requests = missing_ranges(missing, needed.difference(missing))
    print(f'  {symbol}: {len(frame.loc[start:end])} cached daily rows; {len(requests)} missing ranges', flush=True)
    for left, right in requests:
        added = fyers_history(provider, left, right)
        if not added.empty:
            frame = pd.concat([frame, added]).sort_index()
            frame = frame.loc[~frame.index.duplicated(keep='last')]
            temp = daily_path.with_suffix('.tmp')
            frame.rename_axis('date').to_csv(temp)
            temp.replace(daily_path)
        ledger.append(dict(provider=provider, start=str(left.date()), end=str(right.date()), rows=len(added)))
        temp = ledger_path.with_suffix('.tmp')
        temp.write_text(json.dumps(ledger, indent=2))
        temp.replace(ledger_path)
        print(f'    FYERS {left.date()}..{right.date()}: {len(added)} rows', flush=True)
        time.sleep(.35)
    close = pd.to_numeric(frame.loc[start:end, 'close'], errors='coerce').dropna()
    close = close.loc[np.isfinite(close) & close.gt(0)].sort_index()
    close.name = symbol
    close.index.name = 'date'
    return close


def download_data():
    start = pd.Timestamp(START_DATE) - pd.Timedelta(days=400)
    end = pd.Timestamp(END_DATE)
    mapping = symbol_map()
    benchmark = load_instrument('NIFTY500', BENCHMARK_FYERS, start, end)
    if benchmark.empty or not len(benchmark.loc[START_DATE:END_DATE]):
        raise FyersUnavailable('Nifty 500 index history is unavailable; benchmark is required.')
    print(f'Downloading data for {len(UNIVERSE)} ETFs...')
    prices, exclusions = {}, []
    for symbol in UNIVERSE:
        try:
            # Try historical EQ mapping even when absent from today's master,
            # because current membership cannot determine historical availability.
            close = load_instrument(symbol, mapping.get(symbol, f'NSE:{symbol}-EQ'), start, end, benchmark.index)
        except SymbolUnavailable as exc:
            print(f'Warning: {exc}')
            exclusions.append(dict(symbol=symbol, reason='FYERS symbol unavailable'))
            continue
        if len(close) < MIN_HISTORY:
            print(f'Warning: {symbol} excluded — {len(close)} rows, requires {MIN_HISTORY}.')
            exclusions.append(dict(symbol=symbol, reason='insufficient history', rows=len(close)))
            continue
        prices[symbol] = close
    print(f'{len(prices)} ETFs loaded, {len(exclusions)} dropped (insufficient history/unavailable)')
    if not prices:
        raise FyersUnavailable('No ETF has sufficient history; no results produced.')
    audit = dict(source='FYERS cache-first daily OHLC', requested_start=str(start.date()),
                 requested_end=END_DATE, loaded=len(prices), dropped=exclusions,
                 coverage={s: dict(rows=len(p), first=str(p.index[0].date()), last=str(p.index[-1].date())) for s, p in prices.items()},
                 note='Cached complete minute sessions use last regular-minute Close; downloaded candles use FYERS daily Close. No independent split adjustment is applied.')
    (OUTPUT_DIR / 'data_coverage.json').write_text(json.dumps(audit, indent=2))
    return prices, benchmark


def momentum_scores(prices, day):
    scores = {}
    for symbol, series in prices.items():
        history = series.loc[:day]
        if len(history) < MIN_HISTORY:
            continue
        # Today is iloc[-1]; exactly k trading observations earlier is -1-k.
        current = float(history.iloc[-1])
        scores[symbol] = sum((current / float(history.iloc[-1-k]) - 1) * 100 * w
                             for k, w in zip(LB, WEIGHTS))
    return scores


def price_at(prices, symbol, day):
    return float(prices[symbol].loc[:day].iloc[-1])


def backtest(prices, benchmark):
    start, end = pd.Timestamp(START_DATE), pd.Timestamp(END_DATE)
    dates = benchmark.loc[start:end].index
    # Index trading dates establish the exchange schedule. Prices only forward fill.
    rebalances = dates.to_series().groupby(dates.to_period('M')).min().tolist()
    cash, holdings, trades, records, score_rows = float(INITIAL_CAPITAL), {}, [], [], []
    last = start
    trade_id = 0
    previous_value = high_water = float(INITIAL_CAPITAL)
    for day in rebalances:
        cash += cash * LIQUID_RATE / 365 * (day - last).days
        last = day
        for symbol, position in holdings.items():
            position['current_price'] = price_at(prices, symbol, day)
            position['peak_price'] = max(position['peak_price'], position['current_price'])
        scores = momentum_scores(prices, day)
        # Stable universe order provides deterministic tie breaking.
        target = sorted(scores, key=lambda s: -scores[s])[:N_HOLD]
        exited, entered = [], []
        for symbol, position in list(holdings.items()):
            price = position['current_price']
            reason = ('SL' if price <= position['entry_price'] * (1-SL_PCT) else
                      'Trail' if price <= position['peak_price'] * (1-TRAIL_PCT) else
                      'Rotation' if symbol not in target else None)
            if reason:
                cost = position['entry_price'] * position['qty']
                proceeds = price * position['qty']
                cash += proceeds
                trades.append(dict(trade_id=position['trade_id'], symbol=symbol, category=UNIVERSE[symbol],
                                   entry_date=position['entry_date'], exit_date=day,
                                   entry_price=position['entry_price'], exit_price=price, qty=position['qty'],
                                   cost=cost, proceeds=proceeds, pnl_inr=proceeds-cost,
                                   pnl_pct=(price/position['entry_price']-1)*100,
                                   hold_days=(day-position['entry_date']).days,
                                   peak_price=position['peak_price'], exit_reason=reason,
                                   momentum_score_at_entry=position['momentum_score_at_entry']))
                del holdings[symbol]
                exited.append(f'{symbol} ({reason})')
        total = cash + sum(p['qty'] * p['current_price'] for p in holdings.values())
        for symbol in target:
            if symbol in holdings:
                continue
            history = prices[symbol].loc[:day]
            price = float(history.iloc[-1])
            if price <= float(history.iloc[-DMA_PERIOD:].mean()):
                continue
            qty = min(math.floor((total / N_HOLD) / price), math.floor(max(cash, 0) / price))
            if qty <= 0:
                continue
            trade_id += 1
            cash -= qty * price
            holdings[symbol] = dict(trade_id=trade_id, entry_date=day, entry_price=price,
                                    current_price=price, peak_price=price, qty=qty,
                                    momentum_score_at_entry=scores[symbol])
            entered.append(symbol)
        value = cash + sum(p['qty']*p['current_price'] for p in holdings.values())
        high_water = max(high_water, value)
        records.append(dict(rebal_date=day, month_label=day.strftime('%Y-%m'), portfolio_value=value,
                            cash=cash, n_held=len(holdings),
                            **{'monthly_return%': (value/previous_value-1)*100,
                               'cumulative_return%': (value/INITIAL_CAPITAL-1)*100,
                               'drawdown%': (value/high_water-1)*100},
                            holdings=', '.join(holdings), exits=', '.join(exited), entries=', '.join(entered),
                            port_state={s:p['qty'] for s,p in holdings.items()}))
        previous_value = value
        score_rows.extend(dict(rebal_date=day, symbol=s, momentum_score=v,
                               top_6=int(s in target), held=int(s in holdings)) for s,v in scores.items())
        print(f'{day.date()} | Held: {len(holdings)} | Cash: ₹{cash:,.2f} | Portfolio: ₹{value:,.2f}', flush=True)
    if not records:
        raise ValueError('No trading dates in the selected backtest window.')
    # Daily curves: post-rebalance state applies on its date through the next
    # rebalance exclusive. Cash is constant within each segment, per specification.
    segments = []
    for i, record in enumerate(records):
        right = records[i+1]['rebal_date'] if i+1 < len(records) else end + pd.Timedelta(days=1)
        seg_dates = dates[(dates >= record['rebal_date']) & (dates < right)]
        value = pd.Series(record['cash'], index=seg_dates, dtype=float)
        for symbol, qty in record['port_state'].items():
            value += qty * prices[symbol].reindex(seg_dates, method='ffill').fillna(0)
        segments.append(value)
    daily = pd.DataFrame({'portfolio_value': pd.concat(segments)})
    bm = benchmark.reindex(daily.index, method='ffill')
    daily['benchmark_value'] = INITIAL_CAPITAL * bm / bm.iloc[0]
    daily['normalised'] = daily.portfolio_value / daily.portfolio_value.iloc[0] * 100
    daily['bm_normalised'] = bm / bm.iloc[0] * 100
    daily['dd_pct'] = (daily.portfolio_value / daily.portfolio_value.cummax().clip(lower=INITIAL_CAPITAL)-1)*100
    # No extra end-date trading, interest accrual, or forced liquidation.
    last_day = daily.index[-1]
    open_rows = []
    for symbol, position in holdings.items():
        price = price_at(prices, symbol, last_day)
        cost = position['qty'] * position['entry_price']
        value = position['qty'] * price
        open_rows.append(dict(symbol=symbol, category=UNIVERSE[symbol], entry_date=position['entry_date'],
                              entry_price=position['entry_price'], current_price=price, qty=position['qty'],
                              cost=cost, current_value=value, unrealised_pnl_inr=value-cost,
                              **{'unrealised_pnl%': (price/position['entry_price']-1)*100},
                              hold_days=(end-position['entry_date']).days))
    return (pd.DataFrame(records), pd.DataFrame(trades, columns=TRADE_FIELDS),
            pd.DataFrame(open_rows, columns=OPEN_FIELDS), pd.DataFrame(score_rows), daily)


def metrics(monthly, trades, daily):
    returns = monthly['monthly_return%'] / 100
    # Include starting capital in the monthly high-water calculation.
    std = returns.std(ddof=1)
    downside = returns.loc[returns < 0].std(ddof=1)
    years = (pd.Timestamp(END_DATE)-pd.Timestamp(START_DATE)).days / 365.25
    final = float(daily.portfolio_value.iloc[-1])
    cagr = ((final/INITIAL_CAPITAL)**(1/years)-1)*100
    monthly_dd = float(monthly['drawdown%'].min())
    bm_cagr = ((float(daily.benchmark_value.iloc[-1])/INITIAL_CAPITAL)**(1/years)-1)*100
    def ratio(numerator, denominator):
        return float(numerator/denominator) if pd.notna(denominator) and denominator > 0 else float('nan')
    result = {
        'CAGR%': cagr, 'MaxDD%': monthly_dd,
        'Sharpe': ratio(returns.mean()-RF/12, std)*math.sqrt(12),
        'Sortino': ratio(returns.mean()-RF/12, downside)*math.sqrt(12),
        'Calmar': ratio(cagr, abs(monthly_dd)),
        'Volatility%': float(std)*math.sqrt(12)*100,
        'WinRate_M%': float((returns > 0).mean()*100),
        'BM_CAGR%': bm_cagr, 'Alpha%': cagr-bm_cagr,
        'Final_Value': final, 'N_Trades': len(trades),
        'Trade_WR%': float((trades.pnl_inr > 0).mean()*100) if len(trades) else float('nan'),
        'Avg_Hold_Days': float(trades.hold_days.mean()), 'Avg_PnL%': float(trades.pnl_pct.mean()),
        'Best_Trade%': float(trades.pnl_pct.max()), 'Worst_Trade%': float(trades.pnl_pct.min()),
        'Exit_SL': int((trades.exit_reason == 'SL').sum()),
        'Exit_Trail': int((trades.exit_reason == 'Trail').sum()),
        'Exit_Rotation': int((trades.exit_reason == 'Rotation').sum()),
    }
    # Calendar-year returns from daily final marks, anchored to initial capital
    # for the first (possibly partial) year. Final partial year is included.
    annual = {}
    previous = float(INITIAL_CAPITAL)
    for year, frame in daily.groupby(daily.index.year):
        ending = float(frame.portfolio_value.iloc[-1])
        annual[int(year)] = (ending/previous-1)*100
        previous = ending
    return result, annual


def save_excel(monthly, trades, positions, scores, summary, annual):
    rows = list(summary.items()) + [('Daily_MaxDD% (chart)', float(monthly.attrs['daily_max_dd']))]
    rows += [(f'Annual_Return_{year}%', value) for year, value in annual.items()]
    tables = {'Summary': pd.DataFrame(rows, columns=['metric', 'value']),
              'Monthly_Portfolio': monthly[MONTH_FIELDS],
              'Closed_Trades': trades.sort_values('exit_date'),
              'Open_Positions': positions, 'Momentum_Scores': scores}
    temp = EXCEL_PATH.with_name(EXCEL_PATH.stem + '.tmp.xlsx')
    with pd.ExcelWriter(temp, engine='openpyxl') as writer:
        for name, frame in tables.items():
            frame.to_excel(writer, sheet_name=name, index=False)
        for sheet in writer.book:
            sheet.freeze_panes = 'A2'
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[1]:
                cell.fill = PatternFill('solid', fgColor='0D1B2A')
                cell.font = Font(color='FFFFFF', bold=True)
                cell.alignment = Alignment(vertical='center')
            for column in sheet.columns:
                values = [len(str(cell.value)) for cell in column[:100] if cell.value is not None]
                sheet.column_dimensions[column[0].column_letter].width = min(max(values + [12])+2, 65)
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    if isinstance(cell.value, (float, np.floating)):
                        cell.number_format = '#,##0.00'
                    if isinstance(cell.value, pd.Timestamp):
                        cell.number_format = 'yyyy-mm-dd'
        sheet = writer.book['Closed_Trades']
        pnl_column = TRADE_FIELDS.index('pnl_inr') + 1
        for row in sheet.iter_rows(min_row=2):
            color = 'DCFCE7' if row[pnl_column-1].value > 0 else 'FEE2E2'
            for cell in row:
                cell.fill = PatternFill('solid', fgColor=color)
    temp.replace(EXCEL_PATH)
    print(f'Saved: {EXCEL_PATH.name}')


def fmt(value, currency=False):
    if pd.isna(value):
        return 'N/A'
    return ('₹' if currency else '') + f'{value:,.2f}'


def sortable_table(frame, ident, profit_column=None):
    labels = {'trade_id':'Trade#', 'symbol':'Symbol', 'category':'Category',
              'entry_date':'Entry Date', 'exit_date':'Exit Date', 'entry_price':'Entry ₹',
              'exit_price':'Exit ₹', 'qty':'Qty', 'cost':'Cost ₹', 'proceeds':'Proceeds ₹',
              'pnl_inr':'PnL ₹', 'pnl_pct':'PnL%', 'hold_days':'Hold Days',
              'peak_price':'Peak ₹', 'exit_reason':'Exit Reason',
              'momentum_score_at_entry':'Entry Momentum Score', 'current_price':'Current ₹',
              'current_value':'Current Value ₹', 'unrealised_pnl_inr':'Unrealised PnL ₹',
              'unrealised_pnl%':'Unrealised PnL%'}
    headers = ''.join(f'<th onclick="sortTable(\'{ident}\',{i})">{html.escape(labels.get(c,c))} ↕</th>' for i,c in enumerate(frame.columns))
    rows = []
    for _, row in frame.iterrows():
        cls = '' if profit_column is None else ('profit' if row[profit_column] > 0 else 'loss')
        cells = []
        for value in row:
            if isinstance(value, pd.Timestamp):
                key = value.value
                rendered = str(value.date())
            elif isinstance(value, (int, float, np.number)):
                key = float(value) if pd.notna(value) else ''
                rendered = str(int(value)) if isinstance(value, (int, np.integer)) else fmt(value)
            else:
                key = rendered = str(value)
            cells.append(f'<td data-sort="{html.escape(str(key), quote=True)}">{html.escape(rendered)}</td>')
        rows.append(f'<tr class="{cls}">' + ''.join(cells) + '</tr>')
    if not rows:
        rows = [f'<tr><td colspan="{len(frame.columns)}">No records</td></tr>']
    return f'<div class="table-wrap"><table id="{ident}"><thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def save_html(monthly, trades, positions, daily, summary, annual, loaded):
    first_fig = [True]
    def fig_to_div(fig):
        fig.update_layout(template='plotly_dark', paper_bgcolor=BG, plot_bgcolor=BG,
                          font=dict(color='#E5E7EB'), margin=dict(l=55,r=30,t=70,b=55))
        if first_fig[0]:
            first_fig[0] = False
            return pyo.plot(fig, include_plotlyjs=True, output_type='div', auto_open=False)
        return pyo.plot(fig, include_plotlyjs=False, output_type='div', auto_open=False)
    equity = go.Figure()
    equity.add_trace(go.Scatter(x=daily.index, y=daily.normalised, name='ETF Momentum', line=dict(color=AMBER)))
    equity.add_trace(go.Scatter(x=daily.index, y=daily.bm_normalised, name='Nifty 500 B&H', line=dict(color='#9CA3AF',dash='dash')))
    equity.update_layout(title='Daily Portfolio Value — Normalised to 100', yaxis_title='Normalised value', hovermode='x unified')
    max_dd_daily = float(daily.dd_pct.min())
    drawdown = go.Figure(go.Scatter(x=daily.index, y=daily.dd_pct, fill='tozeroy',
                                   line=dict(color=RED), fillcolor='rgba(255,107,122,0.25)', name='Daily drawdown'))
    drawdown.add_hline(y=max_dd_daily, line_dash='dash', line_color=AMBER,
                      annotation_text=f'Daily max drawdown: {max_dd_daily:.2f}%')
    drawdown.update_layout(title='Daily Drawdown', yaxis_title='Drawdown %')
    years = list(range(pd.Timestamp(START_DATE).year, pd.Timestamp(END_DATE).year+1))
    grid = np.full((len(years),12), np.nan)
    for _, row in monthly.iterrows():
        grid[years.index(row.rebal_date.year),row.rebal_date.month-1] = row['monthly_return%']
    bound = max(1,float(np.nanmax(np.abs(grid))))
    heat = go.Figure(go.Heatmap(z=grid, x=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],
                                y=[str(y) for y in years], zmin=-bound,zmax=bound,zmid=0,
                                colorscale=[[0,RED],[.5,'#334155'],[1,GREEN]],
                                text=np.where(np.isnan(grid),'',np.vectorize(lambda v:f'{v:.2f}%')(grid)),
                                texttemplate='%{text}', hoverongaps=False, colorbar=dict(title='Return %')))
    heat.update_layout(title='Rebalance-Month Returns', plot_bgcolor='#334155')
    bars = go.Figure(go.Bar(x=[str(y) for y in annual],y=list(annual.values()),
                            marker_color=[GREEN if v>0 else RED for v in annual.values()],
                            text=[f'{v:.2f}%' for v in annual.values()],textposition='auto'))
    bars.update_layout(title='Calendar-Year Returns (partial years included)', yaxis_title='Return %')
    analysis = make_subplots(rows=2, cols=2, specs=[[{'type':'xy'},{'type':'xy'}],[{'type':'domain'},{'type':'xy'}]],
                             subplot_titles=['Trade PnL Distribution','Hold Duration','Exit Reasons','Category Win Rate'])
    analysis.add_trace(go.Histogram(x=trades.loc[trades.pnl_inr>0,'pnl_pct'],name='Profit',marker_color=GREEN),row=1,col=1)
    analysis.add_trace(go.Histogram(x=trades.loc[trades.pnl_inr<=0,'pnl_pct'],name='Loss',marker_color=RED),row=1,col=1)
    analysis.add_trace(go.Histogram(x=trades.hold_days,name='Hold days',marker_color=AMBER),row=1,col=2)
    counts = trades.exit_reason.value_counts().reindex(['SL','Trail','Rotation'],fill_value=0)
    analysis.add_trace(go.Pie(labels=counts.index,values=counts.values,name='Exits',marker_colors=[RED,AMBER,GREEN]),row=2,col=1)
    wr = trades.groupby('category').pnl_inr.apply(lambda p:(p>0).mean()*100)
    analysis.add_trace(go.Bar(x=wr.index,y=wr.values,name='Category WR',marker_color=GREEN),row=2,col=2)
    analysis.update_xaxes(title_text='PnL %',row=1,col=1)
    analysis.update_xaxes(title_text='Calendar days',row=1,col=2)
    analysis.update_yaxes(title_text='Trades',row=1,col=1)
    analysis.update_yaxes(title_text='Trades',row=1,col=2)
    analysis.update_yaxes(title_text='Win rate %',range=[0,100],row=2,col=2)
    analysis.update_layout(height=800,barmode='overlay')
    cards = ''.join(f'<div class="card"><span>{label}</span><strong>{fmt(summary[key],currency)}{suffix}</strong></div>' for label,key,suffix,currency in [
        ('CAGR','CAGR%','%',False),('MaxDD (monthly)','MaxDD%','%',False),('Sharpe','Sharpe','',False),
        ('Sortino','Sortino','',False),('Calmar','Calmar','',False),('Trade WR','Trade_WR%','%',False),
        ('Alpha','Alpha%','%',False),('Final Value','Final_Value','',True)])
    rules = [
        ('Universe',f'C54: 54 specified ETFs; {loaded} loaded; >=262 total rows required'),
        ('Dates',f'{START_DATE} to {END_DATE}, inclusive; 400 calendar days warmup'),
        ('Initial capital',f'₹{INITIAL_CAPITAL:,.0f}'),('Holdings','Top 6, no substitution below rank 6'),
        ('Lookbacks / weights',f'{LB} trading days / {WEIGHTS}; exactly k observations before current price'),
        ('Schedule','First index trading day each month; all decisions at Close; no intramonth action'),
        ('Entry gate','Close strictly above mean of last 200 available Close observations'),
        ('Allocation','1/6 total portfolio per new entry; integer units capped to available cash; existing holdings drift'),
        ('Exit order','15% hard stop, then 20% trailing stop, then rotation out of top 6'),
        ('Peak','Ratchets only at monthly rebalances; never an intramonth stop'),
        ('Same-date re-entry','A stopped ETF still in top 6 may re-enter if its DMA gate passes, per sequence'),
        ('Cash','5% p.a. simple interest, actual days/365, accrued only on rebalance dates'),
        ('Metrics','Monthly snapshot returns/DD; risk-free 6% p.a.; sample std; Sortino negative returns only'),
        ('CAGR / final mark','Initial capital to final available daily value; years=(END_DATE−START_DATE)/365.25'),
        ('Daily curves','Fixed segment quantities; cash constant between rebalances; chart DD uses daily minimum'),
        ('Annual returns','Daily last-trading-day values vs prior year final value; partial years included'),
        ('Benchmark','Nifty 500 spot index, NSE:NIFTY500-INDEX (original Yahoo identifier ^CRSLDX); never traded'),
        ('Data','FYERS cache first; missing sessions downloaded as daily OHLC; Close only; forward fill without lookahead'),
        ('Cache convention','Complete cached minute sessions use last regular-minute Close. FYERS daily Close may differ.'),
        ('Adjustments','FYERS-provided prices; no independent split adjustment or Yahoo auto-adjustment'),
        ('Trading costs','No fees, slippage, or taxes specified; none applied'),
        ('Final positions','Marked to last available price; no forced sale or terminal cash accrual'),
    ]
    rule_table = '<table><tbody>'+''.join(f'<tr><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>' for k,v in rules)+'</tbody></table>'
    css = '''body{margin:0;background:#0D1B2A;color:#E5E7EB;font:15px system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:28px}h1{color:#FFB547}h2{margin-top:35px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.card{padding:20px;background:#162A40;border:1px solid #334155;border-radius:10px}.card span{display:block;color:#9CA3AF}.card strong{display:block;font-size:25px;margin-top:9px}.table-wrap{overflow:auto;max-height:700px}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:9px;border-bottom:1px solid #334155;text-align:left;white-space:nowrap}th{background:#162A40;position:sticky;top:0;cursor:pointer}.profit{background:rgba(66,214,164,.12)}.loss{background:rgba(255,107,122,.12)}.note{color:#9CA3AF;line-height:1.6}'''
    javascript = '''function sortTable(id,col){const t=document.getElementById(id);const b=t.tBodies[0];const a=Array.from(b.rows);const asc=!(t.dataset.col==col&&t.dataset.order==='asc');a.sort((x,y)=>{let p=x.cells[col].dataset.sort,q=y.cells[col].dataset.sort;let d=p!==''&&q!==''&&Number.isFinite(Number(p))&&Number.isFinite(Number(q))?Number(p)-Number(q):p.localeCompare(q);return asc?d:-d;});a.forEach(r=>b.appendChild(r));t.dataset.col=col;t.dataset.order=asc?'asc':'desc';}'''
    sections = [f'<h1>ETF Momentum Rotation — Backtest Report</h1><p>{START_DATE} — {END_DATE} · Initial capital ₹{INITIAL_CAPITAL:,.0f} · C54 universe: 54 ETFs ({loaded} loaded)</p>',
                '<h2>Performance</h2><div class="cards">'+cards+'</div>',
                '<h2>Portfolio Value Curve — Daily</h2>'+fig_to_div(equity),
                '<h2>Drawdown Curve — Daily</h2>'+fig_to_div(drawdown),
                '<h2>Monthly Returns Heatmap</h2>'+fig_to_div(heat),
                '<h2>Annual Returns</h2>'+fig_to_div(bars),
                '<h2>Trade Analysis</h2>'+fig_to_div(analysis),
                '<h2>Full Closed Trades</h2>'+sortable_table(trades.sort_values('exit_date'),'closed','pnl_inr'),
                '<h2>Open Positions</h2>'+sortable_table(positions,'open','unrealised_pnl_inr'),
                '<h2>Strategy Rules Summary</h2>'+rule_table,
                '<p class="note">Monthly returns measure consecutive first-trading-day snapshots and are labelled by the rebalance month. KPI MaxDD uses monthly snapshots; the drawdown chart uses daily values. Final value includes the last available daily mark. These simulations follow the specified closing-price execution and omit transaction costs.</p>']
    document = '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ETF Momentum Rotation — Backtest Report</title><style>'+css+'</style></head><body><main>'+''.join(sections)+'</main><script>'+javascript+'</script></body></html>'
    temp = HTML_PATH.with_suffix('.tmp.html')
    temp.write_text(document,encoding='utf-8')
    temp.replace(HTML_PATH)
    print(f'Saved: {HTML_PATH.name}')


def main():
    if pd.Timestamp(START_DATE) >= pd.Timestamp(END_DATE) or INITIAL_CAPITAL <= 0:
        raise ValueError('Require START_DATE < END_DATE and positive INITIAL_CAPITAL.')
    print('ETF Momentum Rotation Backtest\n────────────────────────────────')
    print('[1] Skip check → outputs not found — proceeding')
    print('[2] Script → ETF_Momentum_Test_1.py ✓')
    print('[3] Auto-install → yfinance ✓ pandas ✓ numpy ✓ openpyxl ✓ plotly ✓ pyarrow ✓ requests ✓')
    prices, benchmark = download_data()
    print(f'[4] Data → 54 ETFs checked; {len(prices)} loaded ✓')
    monthly, trades, positions, scores, daily = backtest(prices,benchmark)
    print(f'[5] Backtest loop → {len(monthly)} months processed ✓')
    summary, annual = metrics(monthly,trades,daily)
    monthly.attrs['daily_max_dd'] = float(daily.dd_pct.min())
    print(f'[6] Metrics → CAGR {summary["CAGR%"]:.2f}% | MaxDD {summary["MaxDD%"]:.2f}% | Sharpe {summary["Sharpe"]:.2f}')
    for key, value in summary.items():
        print(f'  {key}: {fmt(value, key=="Final_Value")}')
    save_excel(monthly,trades,positions,scores,summary,annual)
    print(f'[7] Excel saved → {EXCEL_PATH.name} ✓')
    save_html(monthly,trades,positions,daily,summary,annual,len(prices))
    print(f'[8] HTML saved → {HTML_PATH.name} ✓')
    launched = webbrowser.open(str(HTML_PATH))
    print('[9] Opening browser → report launched ✓' if launched else '[9] Opening browser → unavailable; open the HTML file manually')


if __name__ == '__main__':
    try:
        main()
    except (FyersUnavailable, ValueError) as exc:
        print(f'Backtest stopped: {exc}')
        sys.exit(1)

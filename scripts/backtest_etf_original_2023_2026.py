"""Original C54 rules, 5L, Jan 2023-Aug 2026; preserves other runs."""
import sys
import json
import hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ETF_Momentum_Test_1 as engine

def main():
    engine.START_DATE = '2023-01-01'
    engine.END_DATE = '2026-08-31'
    engine.INITIAL_CAPITAL = 500_000
    engine.OUTPUT_DIR = ROOT / 'ETF_Momentum_Output' / 'Original_5L_2023_2026Aug'
    engine.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    engine.EXCEL_PATH = engine.OUTPUT_DIR / 'ETF_Momentum_Test_1_Results.xlsx'
    engine.HTML_PATH = engine.OUTPUT_DIR / 'ETF_Momentum_Test_1_Report.html'
    prices, benchmark = engine.download_data()
    monthly, trades, positions, scores, daily = engine.backtest(prices, benchmark)
    summary, annual = engine.metrics(monthly, trades, daily)
    monthly.attrs['daily_max_dd'] = float(daily.dd_pct.min())
    engine.save_excel(monthly, trades, positions, scores, summary, annual)
    engine.save_html(monthly, trades, positions, daily, summary, annual, len(prices))
    daily.to_csv(engine.OUTPUT_DIR / 'daily_equity.csv')
    assert (monthly.cash >= -1e-8).all()
    assert (positions.qty > 0).all()
    assert abs(float(positions.current_value.sum()) + float(monthly.cash.iloc[-1]) - summary['Final_Value']) < .01
    inputs = {s: hashlib.sha256((engine.DAILY_CACHE / s / 'daily.csv').read_bytes()).hexdigest() for s in (*engine.UNIVERSE, 'NIFTY500')}
    payload = dict(start=engine.START_DATE, end=engine.END_DATE, initial_capital=engine.INITIAL_CAPITAL, model='original same-close monthly research model; no costs, unlimited liquidity, 5% cash interest', summary=summary, daily_max_drawdown_pct=float(daily.dd_pct.min()), annual_returns=annual, monthly_cycles=len(monthly), first_rebalance=str(monthly.rebal_date.iloc[0].date()), open_positions=len(positions), input_hashes=inputs, engine_sha256=hashlib.sha256((ROOT/'ETF_Momentum_Test_1.py').read_bytes()).hexdigest())
    (engine.OUTPUT_DIR / 'run_summary.json').write_text(json.dumps(payload, indent=2, default=str))
    print(json.dumps({k:v for k,v in payload.items() if k!='input_hashes'},indent=2,default=str))

if __name__ == '__main__':
    main()

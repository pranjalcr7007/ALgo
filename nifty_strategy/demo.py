from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .config import Config
from .data import store_symbol
from .backtest import run_backtest


def demo(output):
    """Synthetic fixtures, deliberately not historical market performance."""
    output = Path(output)
    rng = np.random.default_rng(31)
    dates = pd.bdate_range("2025-01-01", periods=75)
    index = pd.DatetimeIndex([t for d in dates for t in pd.date_range(d.strftime("%Y-%m-%d")+" 09:15", periods=375, freq="min", tz="Asia/Kolkata")])
    universe = pd.DataFrame({"symbol":["SYNTH_A", "SYNTH_B"]})
    for j, symbol in enumerate(universe.symbol):
        n = len(index)
        changes = .000012 + .00038*np.sin(np.arange(n)/210+j) + rng.normal(0,.00055,n)
        close = (100+j*70)*np.exp(np.cumsum(changes))
        opens = np.r_[close[0], close[:-1]]
        spread = rng.uniform(.0001,.0008,n)*close
        frame = pd.DataFrame({"open":opens, "high":np.maximum(opens,close)+spread,
                              "low":np.minimum(opens,close)-spread, "close":close,
                              "volume":rng.integers(3000,12000,n)}, index=index)
        frame.index.name = "timestamp"
        store_symbol(output/"candles", symbol, frame)
    cfg = Config(fundamentals_enabled=False, ema_period=20, di_period=5, min_turnover=0)
    (output/"synthetic_config.json").write_text(json.dumps(asdict(cfg), indent=2))
    summary = run_backtest(output/"candles", universe, cfg, "2025-01-20", "2025-04-15", output/"backtest")
    summary["SYNTHETIC_DEMO_ONLY"] = True
    (output/"backtest"/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
    return summary

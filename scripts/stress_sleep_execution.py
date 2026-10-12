"""Fixed selected entries with adverse premium-slippage sensitivities; no new selection."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.sleep_strangle import simulate_pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--data', type=Path, default=Path('data/external/sleep-strangle-fyers-aug2026'))
    args = parser.parse_args()
    audit = pd.read_csv(args.run / 'data-quality.csv')
    summaries = []
    for slip in [.004, .008, .016]:
        for mode in ['next_bar', 'same_bar_conservative']:
            trades, curves = [], []
            for row in audit.loc[audit.status.eq('accepted')].itertuples():
                call = pd.read_parquet(args.data / (row.CE.replace(':', '-') + '.parquet'))
                put = pd.read_parquet(args.data / (row.PE.replace(':', '-') + '.parquet'))
                t, _, curve, _ = simulate_pair(call, put, pd.Timestamp(row.entry), row.index,
                    65 if row.index == 'NIFTY' else 20, slippage=slip, mode=mode, tick=.05)
                trades.extend(t)
                curves.append(curve)
            frame = pd.DataFrame(trades)
            combined = pd.concat([c.pnl.rename(i) for i, c in enumerate(curves)], axis=1, sort=True).sort_index().ffill().fillna(0).sum(axis=1)
            summaries.append(dict(adverse_slippage_fraction_of_option_premium_per_side=slip,
                stop_timing=mode, net_pnl=float(frame.pnl.sum()), fees=float(frame.fees.sum()),
                max_drawdown_rupees=float((combined-combined.cummax().clip(lower=0)).min()),
                note='Assumed slippage, not calibrated to historical quotes; fixed entries and lot counts.'))
    pd.DataFrame(summaries).to_csv(args.run / 'execution-stress.csv', index=False)
    print(json.dumps(summaries, indent=2))


if __name__ == '__main__':
    main()

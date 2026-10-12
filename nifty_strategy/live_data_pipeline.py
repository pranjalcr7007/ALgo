"""Promote observed, history-verified bars into the existing strategy cache.

No quote-sampled candle is promoted. Incomplete ETF sessions cannot become
daily OHLCV. Publication retains the full frozen-universe readiness checks.
"""
import pandas as pd

from .live_signals import stamp


class VerifiedBarPublisher:
    def __init__(self, store, cache):
        self.store, self.cache = store, cache

    def promote(self, symbols, *, start, end, now):
        start, end, now = stamp(start), stamp(end), stamp(now)
        universe = set(self.cache.universe['stocks']) | set(self.cache.universe['etfs'])
        if not symbols or len(symbols) != len(set(symbols)) or set(symbols)-universe or start >= end:
            raise ValueError('Unique frozen symbols and ordered time window required')
        result = {}
        for symbol in symbols:
            frame = self.store.frame(symbol, start=start, end=end, verified_only=True, asof=now)
            if frame.empty:
                result[symbol] = dict(status='no_available_verified_bars')
                continue
            item = {}
            if symbol in self.cache.universe['stocks']:
                row = self.cache.ingest('stocks', symbol, frame, available_at=now,
                    source='rupeezy_history', now=now)
                item['stock_minutes'] = row['rows']
            if symbol in self.cache.universe['etfs']:
                days, incomplete = [], []
                for day, values in frame.groupby(frame.index.normalize()):
                    expected = pd.date_range(day+pd.Timedelta(hours=9,minutes=15),
                        periods=375, freq='min')
                    if not expected.equals(values.index) or expected[-1]+pd.Timedelta(minutes=1)>now:
                        incomplete.append(str(day.date()))
                        continue
                    days.append(dict(date=day.tz_localize(None),open=values.open.iloc[0],
                        high=values.high.max(),low=values.low.min(),close=values.close.iloc[-1],
                        volume=values.volume.sum()))
                item['incomplete_etf_sessions'] = incomplete
                if days:
                    row = self.cache.ingest('etfs', symbol, pd.DataFrame(days), available_at=now,
                        source='rupeezy_history', now=now)
                    item['etf_sessions'] = row['rows']
            result[symbol] = dict(status='promoted' if ('stock_minutes' in item or 'etf_sessions' in item)
                else 'no_complete_etf_sessions', **item)
        manifest = self.cache.publish(asof=now)
        return dict(status=manifest['qa_status'],symbols=result,issues=len(manifest['issues']),
            broker_mutations_sent=0)

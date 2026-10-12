# Selective entry experiment

Use `config/selective-technical.json` for an experimental stricter entry profile.
It inherits all unspecified settings from `Config`, including the existing exits,
costs, sizing, timeframes and disabled previous-day/month breakout filters.

All existing entry conditions must pass, plus:

| Setting | Experimental value | Condition |
| --- | --- | --- |
| supertrend_filter | bullish | Latest closed hourly Supertrend direction is bullish |
| min_adx | 20 | Hourly Wilder ADX is at least 20 |
| min_di_gap | 5 | Hourly DI+ minus DI- is at least 5 points |
| require_rising_ema | true | Hourly EMA exceeds its previous hourly value |
| min_signal_close_location | 0.7 | Signal candle closes in the top 30% of its high-low range |

ADX uses the configured DI period. Hourly metrics are calculated before backward
alignment to signal bars, so a forming hourly bar cannot qualify an entry.
Enabled filters reject unavailable values; a zero-range signal candle fails an
enabled close-location filter. Rejected crossovers are skipped, not queued for
later entry. Exit rules are unaffected.

New numeric filters default to zero (disabled) and the EMA slope filter defaults
to false. Existing configurations preserve their entry behavior. Adding config
fields changes config fingerprints, so existing alert deduplication identities
should not be treated as identical across this code update.

These thresholds are research starting values, not optimized or validated
improvements. Compare full portfolio results, including filtered-out winners,
with the baseline before adopting. Fewer signals alone do not establish lower
losses or better returns.

## Donchian breakout variant

`config/selective-donchian.json` adds `donchian_entry_period: 20` to the
selective profile. The signal close must strictly exceed the highest high of
the preceding 20 completed signal bars, excluding the current candle. With
15-minute signals these are 20 intraday bars across session boundaries, not
20 daily candles. Missing/incomplete bars are excluded by the existing resampler.
The filter fails until all 20 reference bars exist. Zero disables it.

This adapts the Donchian price-channel breakout entry concept described by
[TradingView](https://www.tradingview.com/support/solutions/43000502253-donchian-channels-dc/).
It is an additional close-confirmed entry condition, not a reproduction of a
complete Turtle system. All existing conditions must pass on the same signal;
failed entries are not queued. Exits and sizing remain those of the selective
profile. Popularity does not establish profitability for this combination.

## 51-week-high variant

`config/selective-51-week-high.json` adds `previous_51_week_high: true` to the
selective profile without the Donchian condition. A 15-minute signal candle must
close through the high of the prior 51 fully completed Friday-ended calendar
weeks. It must be a fresh cross: a signal already above the level does not pass.
The current week is excluded, as are partial or missing daily sessions. The
filter does not become available until 51 completed weeks of history exist.
Existing entry conditions, exits, position sizing, and cost assumptions remain
unchanged.

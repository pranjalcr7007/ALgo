"""Causal, selective support-bounce signals using cached complete daily bars."""
import numpy as np
import pandas as pd

from .daily_pullback import decisions as mean_features
from .support_resistance import SRSettings, bounded_clusters, confirmed_pivots, reaction_episodes


SETTINGS = SRSettings(lookback=252, pivot_bars=3, min_reactions=3, reaction_atr=1.5,
    reaction_sessions=10, separation_sessions=10, recent_sessions=60)


def support_at(daily, pivots, day, atr):
    """Only prior-day confirmed pivots and completed reactions count as evidence."""
    stamp = daily.index[day]
    available = [p for p in pivots if p['side'] == 'support' and p['available_at'] < stamp
                 and day-SETTINGS.lookback <= p['position'] < day]
    zones = []
    reaction_daily = daily.copy(deep=False)
    # Cache indices are session dates; a close break is known at 15:30, not midnight.
    reaction_daily.index = daily.index.normalize()+pd.Timedelta(hours=15, minutes=30)
    for group in bounded_clusters(available, .5*atr):
        center = float(np.median([p['price'] for p in group]))
        lower, upper = center-.25*atr, center+.25*atr
        prior_closes = daily.close.iloc[:day]
        breaks = prior_closes.index[prior_closes < lower-.1*atr]
        last_break = breaks[-1].normalize()+pd.Timedelta(hours=15, minutes=30) if len(breaks) else None
        episodes = reaction_episodes(group, reaction_daily, day-1, atr, 'support', lower, upper, last_break, SETTINGS)
        if len(episodes) < 3 or day-episodes[-1][0] > 60:
            continue
        zones.append(dict(lower=lower, upper=upper, atr=atr, reactions=len(episodes), last_reaction=episodes[-1][1]))
    return zones


def decisions(daily, confirmation='strict'):
    if confirmation not in {'strict', 'support_bounce'}:
        raise ValueError('Unknown support confirmation policy')
    window, min_volume, min_location = (3, 1.5, .75) if confirmation == 'strict' else (5, 1.2, .65)
    result = daily.copy()
    if not {'sma50', 'sma200', 'atr'} <= set(result):
        result = mean_features(daily)
    result['buy'] = False
    result['setup'] = False
    for name in ('stop_reference', 'target_reference', 'support_lower', 'support_upper',
                 'support_reactions', 'selection_score'):
        result[name] = np.nan
    result['setup_time'] = pd.Series(pd.NaT, index=daily.index, dtype=daily.index.dtype)
    result['volume_reference'] = daily.volume.rolling(20).median()
    prior_volume = daily.volume.shift(1).rolling(20).median()
    rising = result.sma200 > result.sma200.shift(20)
    pivots = confirmed_pivots(daily, 3)
    active = None
    funnel = dict(active_setup_days=0, structural_invalidations=0, expired_setups=0,
                  target_already_recovered=0, price_confirmations=0, candle_confirmations=0,
                  volume_confirmations=0, reward_risk_confirmations=0)
    for i, (stamp, row) in enumerate(result.iterrows()):
        if active is not None:
            funnel['active_setup_days'] += 1
            begin, zone, stop, target, setup_stamp = active
            if i-begin > window or row.low <= stop or row.close < zone['lower']-.1*zone['atr'] or row.close >= target:
                key = ('structural_invalidations' if row.low <= stop or row.close < zone['lower']-.1*zone['atr']
                       else 'target_already_recovered' if row.close >= target else 'expired_setups')
                funnel[key] += 1
                active = None
            elif i > begin:
                location = (row.close-row.low)/(row.high-row.low) if row.high > row.low else 0.
                volume_ratio = row.volume/prior_volume.iloc[i] if prior_volume.iloc[i] > 0 else 0.
                rr = (target-row.close)/(row.close-stop+row.close*.005)
                prior_reference = daily.high.iloc[i-1] if confirmation == 'strict' else daily.close.iloc[i-1]
                price_ok = row.close > prior_reference and row.close > zone['upper']
                candle_ok = row.close > row.open and location >= min_location
                funnel['price_confirmations'] += int(price_ok)
                funnel['candle_confirmations'] += int(price_ok and candle_ok)
                funnel['volume_confirmations'] += int(price_ok and candle_ok and volume_ratio >= min_volume)
                funnel['reward_risk_confirmations'] += int(price_ok and candle_ok and volume_ratio >= min_volume and rr >= 2)
                if (price_ok and candle_ok and volume_ratio >= min_volume and rr >= 2
                        and rising.iloc[i]):
                    result.loc[stamp, ['buy', 'stop_reference', 'target_reference', 'support_lower',
                        'support_upper', 'support_reactions', 'selection_score']] = [True, stop, target,
                        zone['lower'], zone['upper'], zone['reactions'],
                        zone['reactions']+min(rr, 5)/10+min(volume_ratio, 3)/100]
                    result.loc[stamp, 'setup_time'] = setup_stamp
                    active = None
                    continue
        if active is None and rising.iloc[i] and row.close <= row.sma50-2*row.atr:
            zones = [z for z in support_at(daily, pivots, i, row.atr)
                     if row.low <= z['upper']+.1*row.atr and row.high >= z['lower']
                     and row.low > z['lower']-.25*row.atr
                     and row.close > z['lower']-.1*row.atr]
            if zones:
                zone = max(zones, key=lambda z: (z['reactions'], z['last_reaction'], z['upper']))
                active = (i, zone, zone['lower']-.25*row.atr, row.sma50, stamp)
                result.loc[stamp, 'setup'] = True
    result.attrs['gate_funnel'] = funnel
    return result

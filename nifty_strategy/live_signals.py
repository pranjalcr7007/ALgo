"""Causal completed-candle adapters shared by paper/live-shadow execution."""
import hashlib

import numpy as np
import pandas as pd

from .config import load_config
from .entry_stretch import hourly_stretch
from .etf_rotation import UNIVERSE, exit_reason, momentum_exit_flags, rank_at, validate_daily
from .fundamental_screen import apply_screen
from .shared_etf import review_dates
from .strategy import TZ, resample_closed, signals, validate_minutes
from .support_resistance import SRSettings, build_level_book
from .live_feature_cache import SessionFeatureCache


def stamp(value):
    result = pd.Timestamp(value)
    if result.tzinfo is None:
        raise ValueError('Event timestamps must include a timezone')
    return result.tz_convert(TZ)


class SessionCalendar:
    """Explicit supplied sessions; never guesses holidays from weekdays."""
    def __init__(self, sessions, *, source):
        if not source:
            raise ValueError('Session source required')
        self.sessions = pd.DatetimeIndex(pd.to_datetime(sessions)).normalize()
        if self.sessions.tz is not None or self.sessions.has_duplicates or not self.sessions.is_monotonic_increasing:
            raise ValueError('Supply unique ordered timezone-naive session dates')
        self.source = source

    def is_open(self, value):
        value = stamp(value)
        day = value.tz_localize(None).normalize()
        return day in self.sessions and day+pd.Timedelta(hours=9,minutes=15) <= value.tz_localize(None) < day+pd.Timedelta(hours=15,minutes=30)

    def next_execution(self, value):
        value = stamp(value)
        for day in self.sessions[self.sessions >= value.tz_localize(None).normalize()]:
            opening = day.tz_localize(TZ)+pd.Timedelta(hours=9,minutes=15)
            close = day.tz_localize(TZ)+pd.Timedelta(hours=15,minutes=30)
            if value < close:
                return max(value,opening)
        raise ValueError('Next session missing from supplied calendar')

    def elapsed(self, start, end):
        first, last = stamp(start).tz_localize(None).normalize(), stamp(end).tz_localize(None).normalize()
        if first not in self.sessions or last not in self.sessions:
            raise ValueError('Position session missing from calendar')
        return int(self.sessions.searchsorted(last)-self.sessions.searchsorted(first))


def decision(strategy, symbol, side, reason, available_at, calendar, **details):
    available = stamp(available_at)
    identity = f'{strategy}|{symbol}|{side}|{reason}|{available.isoformat()}|{details.get("position_id","")}'
    return dict(signal_id=hashlib.sha256(identity.encode()).hexdigest()[:40], strategy=strategy,
        symbol=symbol, side=side, reason=reason, available_at=available.isoformat(),
        executable_at=calendar.next_execution(available).isoformat(), **details)


class LiveSignalEngine:
    def __init__(self, production_config, signal_config, calendar, quarters=None, *, etf_universe=None, price_scale_starts=None,
                 etf_stop_review=None):
        self.production = production_config
        self.config = load_config(signal_config)
        self.settings = SRSettings()
        self.calendar, self.quarters = calendar, quarters
        self.price_scale_starts = price_scale_starts or {}
        # Closes at which the 15% stop and 20% trailing stop are checked.
        self.etf_stop_review = etf_stop_review or production_config.get('etf_percentage_stop_review','monthly')
        if self.etf_stop_review not in ('monthly','daily'):
            raise ValueError('Invalid ETF stop review')
        self.last_checks = {}
        self.features = SessionFeatureCache(calendar)
        self.etf_universe = tuple(etf_universe) if etf_universe is not None else tuple(
            s for s in UNIVERSE if s not in production_config.get('etf_excluded_symbols',[]))

    def completed_minutes(self, frame, asof):
        now = stamp(asof)
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            raise ValueError('Minute index must be timezone-aware')
        eligible = frame.loc[frame.index+pd.Timedelta(minutes=1) <= now]
        if ((eligible.index.microsecond != 0) | (eligible.index.nanosecond != 0)).any():
            raise ValueError('Off-minute timestamps')
        eligible = validate_minutes(eligible)
        days = eligible.index.tz_localize(None).normalize()
        if not days.isin(self.calendar.sessions).all():
            raise ValueError('Candle session absent from supplied calendar')
        return eligible

    def swing(self, symbol, frame, asof):
        from dataclasses import replace
        now = stamp(asof)
        # Entries already expire 30 seconds after a completed signal. Avoid an
        # expensive historical calculation when that window cannot be open.
        opening=now.normalize()+pd.Timedelta(hours=9,minutes=15)
        if (not self.calendar.is_open(now) or
                (now-opening).total_seconds()%(self.config.signal_minutes*60)>30):
            return None
        minutes, bars = self.features.prepare(symbol, frame, now)
        if minutes.empty:
            return None
        cfg = replace(self.config, fundamental_screen='none')
        rows = signals(minutes,cfg,asof=now,resampler=bars)
        # The live decision consumes only the latest row; the screen's rolling
        # price reference still uses the complete observed minute history.
        since = self.price_scale_starts.get(symbol)
        rows = apply_screen(rows.tail(1),minutes if since is None else minutes.loc[since:],
            self.quarters.loc[self.quarters.symbol.eq(symbol)] if self.quarters is not None else None,
            self.config.fundamental_screen,max_age_days=self.config.fundamental_max_age_days,resampler=bars,
            reference_minutes=300)
        features = hourly_stretch(minutes,resampler=bars)
        if rows.empty or features.empty:
            return None
        row = rows.iloc[-1]
        available = rows.index[-1]
        feature = features.loc[features.index <= available].iloc[-1]
        stretch = float(feature.stretch)
        ready = np.isfinite(stretch) and stretch <= self.production['swing_entry_stretch_atr']
        self.last_checks[symbol] = dict(available_at=available.isoformat(),technical_buy=bool(row.buy),
            fundamental_ok=bool(row.entry_fundamental_ok),fundamental_status=row.entry_fundamental_status,
            stretch=stretch if np.isfinite(stretch) else None)
        if not bool(row.buy) or not bool(row.entry_fundamental_ok) or not ready:
            return None
        # No postponed entry after missing/late data; session-close signals may wait for next open.
        executable = self.calendar.next_execution(available)
        if now > executable+pd.Timedelta(seconds=30):
            return None
        book = build_level_book(minutes,self.settings)
        zone = book.nearest(available,float(row.close),'support')
        support = None if zone is None else dict(zone_id=zone.zone_id,lower=zone.lower,upper=zone.upper,
            atr=zone.atr,available_at=zone.available_at.isoformat(),frozen_at=available.isoformat())
        return decision('swing',symbol,'BUY','technical_fundamental_veto_2atr',available,self.calendar,
            signal_close=float(row.close),support=support,stretch=stretch,
            median_volume=float(minutes.volume.tail(20).median()))

    def swing_exit(self, position, frame, asof):
        now = stamp(asof)
        minutes = self.completed_minutes(frame,now)
        hours = resample_closed(minutes,60,now)
        support = position.get('support')
        if support and not hours.empty and hours.index[-1] >= stamp(position['entry_at']):
            if hours.close.iloc[-1] < support['lower']-self.settings.break_buffer*support['atr']:
                return decision('swing',position['symbol'],'SELL','support_break',hours.index[-1],self.calendar,
                    position_id=position['id'])
        return self.swing_time_exit(position,now)

    def swing_time_exit(self,position,asof):
        now=stamp(asof)
        if self.calendar.is_open(now) and self.calendar.elapsed(position['entry_at'],now) >= self.config.max_holding_sessions:
            return decision('swing',position['symbol'],'SELL','max_holding',now,self.calendar,position_id=position['id'])
        return None

    def etfs(self, frames, asof, positions, *, availability=None,allow_partial=False):
        """Daily sources must explicitly confirm that the signal session is completed."""
        now = stamp(asof)
        self.etf_data_omissions=[]
        if set(frames)-set(self.etf_universe):raise ValueError('ETF outside frozen universe')
        if not allow_partial and set(frames) != set(self.etf_universe):
            raise ValueError('ETF ranking requires the whole frozen universe; no silent competitor exclusions')
        days = self.calendar.sessions
        finished = days[days.tz_localize(TZ)+pd.Timedelta(hours=15,minutes=30) <= now]
        if not len(finished):
            return []
        day = finished[-1]
        close_time = day.tz_localize(TZ)+pd.Timedelta(hours=15,minutes=30)
        validated = {}
        for symbol in self.etf_universe:
            try:
                if symbol not in frames:raise ValueError('missing_source')
                if availability is None or symbol not in availability or stamp(availability[symbol]) > now:
                    raise ValueError('Confirmed daily publication availability required for each ETF')
                if stamp(availability[symbol]) < close_time:
                    raise ValueError('Daily data cannot be confirmed before the session close')
                frame=validate_daily(frames[symbol]).loc[:day]
                if frame.empty or day not in frame.index:
                    raise ValueError(f'Missing current completed ETF session: {symbol}')
                validated[symbol]=frame
            except (ValueError,KeyError,TypeError) as exc:
                if not allow_partial:raise
                self.etf_data_omissions.append(dict(category='etfs',symbol=symbol,reason=str(exc)))
        weeks = set(review_dates(days,self.production['etf_review_frequency']))
        stop_days = set(days) if self.etf_stop_review=='daily' else set(review_dates(days,'monthly'))
        output, targets = [], []
        rankable=set()
        if day in weeks:
            if allow_partial:
                candidates=[]
                for order,symbol in enumerate(self.etf_universe):
                    if symbol not in validated:continue
                    try:
                        rows,_=rank_at(validated,day,days,universe=[symbol])
                        if rows[0]['status']!='eligible':raise ValueError('insufficient_history')
                        candidates.append(dict(rows[0],order=order))
                        rankable.add(symbol)
                    except ValueError as exc:
                        self.etf_data_omissions.append(dict(category='etfs',symbol=symbol,reason=str(exc)))
                targets=sorted(candidates,key=lambda r:(-r['score'],r['order']))[:6]
            else:
                _, targets = rank_at(validated,day,days,universe=list(validated))
        target_names = {r['symbol'] for r in targets}
        for p in positions:
            if p['strategy'] != 'etf':
                continue
            if p.get('entry_at') and stamp(p['entry_at'])>close_time:
                continue
            symbol = p['symbol']
            if symbol not in validated:
                if allow_partial:continue
                raise ValueError('Held ETF missing from signal universe')
            frame = validated[symbol]
            flags = momentum_exit_flags(frame.close,days,self.production['etf_exit_sma'],self.production['etf_exit_confirmations'])
            reason = f'daily_momentum_sma{self.production["etf_exit_sma"]}' if bool(flags.loc[day]) else None
            peak = float(p['peak'])
            rotation_known=not allow_partial or symbol in rankable
            if day in stop_days:
                if self.etf_stop_review=='daily' and p.get('entry_at'):
                    # Closes on days the computer was off still count towards the peak.
                    since = stamp(p['entry_at']).tz_localize(None).normalize()
                    peak = max([peak,*frame.close.loc[since:].astype(float)])
                peak,stop_reason,_ = exit_reason(float(p['average_price']),peak,float(frame.close.loc[day]),
                    symbol in target_names if day in weeks and rotation_known else True)
                reason = reason or stop_reason
            elif day in weeks and rotation_known and symbol not in target_names:
                reason = reason or 'Rotation'
            if reason:
                output.append(decision('etf',symbol,'SELL',reason,close_time,self.calendar,position_id=p['id']))
            p['next_monthly_peak'] = peak
        held = {p['symbol'] for p in positions}
        exited = {r['symbol'] for r in output}
        for rank, row in enumerate(targets, 1):
            if row['entry_gate'] and row['symbol'] not in held and row['symbol'] not in exited:
                output.append(decision('etf',row['symbol'],'BUY','weekly_rotation',close_time,self.calendar,
                    rank=rank,signal_close=row['close'],median_volume=row['median_volume'],support=None))
        return sorted(output,key=lambda r:(r['side']=='BUY',r['symbol']))

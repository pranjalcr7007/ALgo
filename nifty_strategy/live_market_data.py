"""Isolated current-bar cache and whole-universe publication, never synthetic bars."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import fcntl
from contextlib import contextmanager

import numpy as np
import pandas as pd

from .etf_rotation import validate_daily
from .execution import encoded
from .live_signals import stamp
from .rupeezy_marketdata import ensure_space
from .strategy import validate_minutes

LIVE_CACHE_RESERVE_BYTES=2*1024**3
METADATA_WRITE_ALLOWANCE_BYTES=1024**2


def atomic_json(path,value):
    path=Path(path)
    if path.is_symlink():
        raise ValueError('Cache symlinks refused')
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(prefix='.publish-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:
            os.fchmod(f.fileno(),0o600)
            f.write(encoded(value))
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


class LiveMarketCache:
    def __init__(self,root,calendar,stocks,etfs,*,calendar_verified=False,reserve_bytes=LIVE_CACHE_RESERVE_BYTES):
        self.root=Path(root)
        if self.root.is_symlink():
            raise ValueError('Cache root symlink refused')
        self.calendar=calendar
        self._validated_sources={}
        self.calendar_verified=calendar_verified is True
        self.reserve_bytes=reserve_bytes
        self.universe=dict(stocks=tuple(stocks),etfs=tuple(etfs))
        if any(not names or len(names)!=len(set(names)) for names in self.universe.values()):
            raise ValueError('Whole frozen unique universes required')
        self.binding=hashlib.sha256(encoded(dict(universe=self.universe,calendar_source=calendar.source,
            calendar_sessions=[str(d.date()) for d in calendar.sessions],calendar_verified=self.calendar_verified)).encode()).hexdigest()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        catalog=self.root/'catalog.local.json'
        if catalog.is_symlink():
            raise ValueError('Cache catalog symlink refused')
        self.catalog=json.loads(catalog.read_text()) if catalog.exists() else dict(binding=self.binding,stocks={},etfs={})
        if self.catalog.get('binding')!=self.binding:
            raise ValueError('Live cache universe/calendar changed; explicit migration required')

    def ingest(self,category,symbol,frame,*,available_at,source,now):
        with self._catalog_lock():
            return self._ingest(category,symbol,frame,available_at=available_at,source=source,now=now)

    @contextmanager
    def _catalog_lock(self):
        fd=os.open(self.root/'catalog.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            path=self.root/'catalog.local.json'
            if path.is_symlink():raise ValueError('Cache catalog symlink refused')
            if path.exists():
                catalog=json.loads(path.read_text())
                if catalog.get('binding')!=self.binding:raise ValueError('Live cache binding changed')
                self.catalog=catalog
            yield
        finally:
            os.close(fd)

    def _ingest(self,category,symbol,frame,*,available_at,source,now):
        if category not in self.universe or symbol not in self.universe[category] or not re.fullmatch(r'[A-Z0-9&_.-]+',symbol):
            raise ValueError('Symbol outside frozen universe')
        when,available=stamp(now),stamp(available_at)
        if available>when or source not in {'canonical_seed','rupeezy_history'}:
            raise ValueError('Observed provider availability and supported provenance required')
        if category=='stocks':
            frame=validate_minutes(frame)
            if (frame.index.microsecond!=0).any() or (frame.index.nanosecond!=0).any():
                raise ValueError('Off-minute provider timestamp')
            if len(frame) and frame.index[-1]>when.floor('min'):
                raise ValueError('Provider returned future bars')
            frame=frame.loc[frame.index+pd.Timedelta(minutes=1)<=available]
            sessions=frame.index.tz_localize(None).normalize()
        else:
            frame=validate_daily(frame.reset_index() if 'date' not in frame else frame)
            if frame.index.tz is not None or (len(frame) and frame.index[-1]>when.tz_localize(None).normalize()):
                raise ValueError('Provider returned future or timezone-ambiguous daily bars')
            frame=frame.loc[frame.index.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)<=available]
            sessions=frame.index
        if frame.empty or not sessions.isin(self.calendar.sessions).all():
            raise ValueError('Empty completed source or unverified session dates')
        if (frame.volume.mod(1)!=0).any():
            raise ValueError('Whole share-volume units required')
        old=self.catalog[category].get(symbol)
        path=self.root/category/(symbol+('.parquet' if category=='stocks' else '.csv'))
        if path.is_symlink():
            raise ValueError('Cache data symlink refused')
        sources=[source]
        if old:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=old['sha256']:
                raise ValueError('Existing live cache source hash changed')
            previous=pd.read_parquet(path) if category=='stocks' else validate_daily(pd.read_csv(path))
            overlap=previous.index.intersection(frame.index)
            if not len(overlap):
                raise ValueError('Provider continuity requires overlapping observed bars')
            if not np.allclose(frame.loc[overlap,['open','high','low','close','volume']].to_numpy(),
                    previous.loc[overlap,['open','high','low','close','volume']].to_numpy(),rtol=0,atol=1e-8):
                raise ValueError('Price-adjustment/provider overlap mismatch; explicit repair required')
            frame=pd.concat([previous.loc[~previous.index.isin(frame.index)],frame]).sort_index()
            sources=sorted(set(old['sources']+[source]))
        ensure_space(self.root,self.reserve_bytes)
        payload=(frame.to_parquet(compression='zstd') if category=='stocks' else
            frame.reset_index().to_csv(index=False).encode('utf-8'))
        ensure_space(self.root,self.reserve_bytes+len(payload)+METADATA_WRITE_ALLOWANCE_BYTES)
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        fd,name=tempfile.mkstemp(prefix='.bars-',dir=path.parent)
        try:
            with os.fdopen(fd,'wb') as f:
                os.fchmod(f.fileno(),0o600)
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            ensure_space(self.root,self.reserve_bytes+METADATA_WRITE_ALLOWANCE_BYTES)
            os.replace(name,path)
        finally:
            Path(name).unlink(missing_ok=True)
        item=dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            available_at=available.isoformat(),sources=sources,first=str(frame.index[0]),last=str(frame.index[-1]),rows=len(frame))
        self.catalog[category][symbol]=item
        atomic_json(self.root/'catalog.local.json',self.catalog)
        return item

    def publish(self,*,asof,data_policy='strict'):
        with self._catalog_lock():
            if data_policy=='available':
                return self._publish_available(asof=asof)
            if data_policy!='strict':raise ValueError('Unknown data policy')
            return self._publish(asof=asof)

    def _publish_available(self,*,asof):
        when=stamp(asof)
        completed=self.calendar.sessions[self.calendar.sessions.tz_localize('Asia/Kolkata')+
            pd.Timedelta(hours=15,minutes=30)<=when]
        last_day=completed[-1] if len(completed) else None
        issues=[]
        if not self.calendar_verified:issues.append(dict(reason='calendar_not_reviewed'))
        if not self.calendar.is_open(when):issues.append(dict(reason='outside_verified_ordinary_session'))
        selected=dict(stocks={},etfs={})
        skipped=[]
        for category,names in self.universe.items():
            for symbol in names:
                try:
                    item=self.catalog[category].get(symbol)
                    if not item:raise ValueError('missing_source')
                    path=Path(item['path'])
                    if (path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve())
                            or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']):
                        raise ValueError('source_hash_changed')
                    available=stamp(item['available_at'])
                    if available>when:raise ValueError('future_source_availability')
                    key=(category,symbol,item['sha256'])
                    known=self._validated_sources.get(key)
                    if known is not None:
                        if category=='stocks':
                            if known+pd.Timedelta(minutes=1)>min(when,available):
                                raise ValueError('future_or_unconfirmed_completed_bar')
                        elif last_day is None or known!=last_day or available<last_day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30):
                            raise ValueError('latest_completed_etf_session_missing')
                        selected[category][symbol]=item
                        continue
                    if category=='stocks':
                        frame=validate_minutes(pd.read_parquet(path))
                        if frame.empty:raise ValueError('empty_source')
                        if frame.index[-1]+pd.Timedelta(minutes=1)>min(when,available):
                            raise ValueError('future_or_unconfirmed_completed_bar')
                        if ((frame.index.microsecond!=0)|(frame.index.nanosecond!=0)).any():
                            raise ValueError('off_minute_timestamp')
                        dates=frame.index.tz_localize(None).normalize()
                    else:
                        frame=validate_daily(pd.read_csv(path))
                        if last_day is None or last_day not in frame.index:
                            raise ValueError('latest_completed_etf_session_missing')
                        if (frame.index.tz is not None or frame.index[-1]>last_day or
                            available<last_day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)):
                            raise ValueError('future_or_unconfirmed_daily_bar')
                        dates=frame.index
                    if not dates.isin(self.calendar.sessions).all():raise ValueError('unverified_session')
                    self._validated_sources[key]=frame.index[-1]
                    selected[category][symbol]=item
                except (ValueError,OSError,KeyError,TypeError) as exc:
                    skipped.append(dict(category=category,symbol=symbol,
                        reason=str(exc) if isinstance(exc,ValueError) else type(exc).__name__))
        if not selected['stocks'] and not selected['etfs']:issues.append(dict(reason='no_usable_sources'))
        manifest=dict(as_of=when.isoformat(),qa_status='passed' if not issues else 'blocked',
            **selected,issues=issues,skipped_sources=skipped,data_policy='available',
            universe_binding=self.binding,broker_mutations_sent=0,entry_window_seconds=30,
            source='observed_history_not_sampled_tick_reconstruction',
            coverage_complete=False,corporate_actions_independently_certified=False)
        atomic_json(self.root/'manifest.local.json',manifest)
        return manifest

    def _publish(self,*,asof):
        when=stamp(asof)
        completed=self.calendar.sessions[
            self.calendar.sessions.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)<=when]
        daily=completed[-1] if len(completed) else None
        issues=[]
        if not self.calendar_verified:issues.append(dict(reason='calendar_not_reviewed'))
        if not self.calendar.is_open(when):issues.append(dict(reason='outside_verified_ordinary_session'))
        current=when.floor('min')
        expected=pd.date_range(when.normalize()+pd.Timedelta(hours=9,minutes=15),current-pd.Timedelta(minutes=1),freq='min')
        for category,names in self.universe.items():
            for symbol in names:
                item=self.catalog[category].get(symbol)
                if not item:
                    issues.append(dict(category=category,symbol=symbol,reason='missing_source'))
                    continue
                path=Path(item['path'])
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:
                    issues.append(dict(category=category,symbol=symbol,reason='source_hash_changed'))
                    continue
                if stamp(item['available_at'])>when:
                    issues.append(dict(category=category,symbol=symbol,reason='future_source_availability'))
                    continue
                if category=='stocks':
                    frame=pd.read_parquet(path)
                    # At the opening bell an empty current-day window must not pass stale history.
                    previous=(pd.date_range(daily.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9,minutes=15),
                        daily.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=29),freq='min')
                        if daily is not None else pd.DatetimeIndex([],tz='Asia/Kolkata'))
                    missing=previous.union(expected).difference(frame.index)
                    if daily is None:
                        issues.append(dict(category=category,symbol=symbol,reason='prior_completed_session_unknown'))
                    if len(missing):
                        issues.append(dict(category=category,symbol=symbol,reason='current_completed_minutes_missing',count=len(missing)))
                    if frame.index[-1]+pd.Timedelta(minutes=1)>current:
                        issues.append(dict(category=category,symbol=symbol,reason='future_completed_bar'))
                else:
                    frame=validate_daily(pd.read_csv(path))
                    window=frame.index[-262:]
                    expected_days=self.calendar.sessions[(self.calendar.sessions>=window[0])&(self.calendar.sessions<=daily)] if daily is not None else []
                    if daily is None or daily not in frame.index or not pd.DatetimeIndex(expected_days).equals(window):
                        issues.append(dict(category=category,symbol=symbol,reason='completed_daily_window_missing_or_gapped'))
        manifest=dict(as_of=when.isoformat(),qa_status='passed' if not issues else 'blocked',
            stocks=self.catalog['stocks'],etfs=self.catalog['etfs'],issues=issues,
            universe_binding=self.binding,broker_mutations_sent=0,
            entry_window_seconds=30,source='observed_history_not_sampled_tick_reconstruction',
            corporate_actions_independently_certified=False)
        atomic_json(self.root/'manifest.local.json',manifest)
        return manifest


def validate_fresh_manifest(manifest,*,now,max_age_seconds=30):
    if not 0<max_age_seconds<=30:
        raise ValueError('Entry-window freshness cannot be relaxed')
    if not 0<=(stamp(now)-stamp(manifest['as_of'])).total_seconds()<=max_age_seconds:
        raise ValueError('Whole-universe manifest stale or future-dated')
    if manifest.get('qa_status')!='passed' or manifest.get('issues') not in (None,[]):
        raise ValueError('Whole-universe source QA is blocked')

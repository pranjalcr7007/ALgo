"""Local observed-tick candles and explicit broker-history reconciliation.

Quote snapshots are not an exchange trade tape. Observed OHLCV stays provisional
until a completed historical candle confirms or repairs it. Missing minutes are
recorded as missing, never forward-filled.
"""
import json
import math
from pathlib import Path
import sqlite3

import pandas as pd

from .live_signals import stamp
from .execution import encoded
from .strategy import validate_minutes


class LiveBarStore:
    def __init__(self,path,symbols,calendar):
        path=Path(path)
        if path.is_symlink() or not symbols or len(symbols)!=len(set(symbols)):
            raise ValueError('Private store and unique frozen symbols required')
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS bars (symbol TEXT, minute TEXT, payload TEXT NOT NULL, PRIMARY KEY(symbol,minute))')
        self.db.execute('CREATE TABLE IF NOT EXISTS bar_meta (key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        binding=encoded(dict(symbols=sorted(symbols),calendar=calendar.source))
        old=self.db.execute('SELECT payload FROM bar_meta WHERE key=?',('binding',)).fetchone()
        if old and old[0]!=binding:
            self.db.close()
            raise ValueError('Live bar store universe/calendar changed')
        with self.db:self.db.execute('INSERT OR IGNORE INTO bar_meta VALUES (?,?)',('binding',binding))
        self.symbols=set(symbols)
        self.calendar=calendar
        self.previous={}
        self.pending={}
        self.generation=0

    def disconnected(self):
        self.generation+=1
        self.previous.clear()
        for row in self.pending.values():
            row['issues']=sorted(set(row['issues']+['feed_disconnected']))

    def tick(self,symbol,row):
        if symbol not in self.symbols:
            raise ValueError('Tick symbol outside frozen universe')
        received=pd.Timestamp(row['received_unix_ns'],unit='ns',tz='UTC').tz_convert('Asia/Kolkata')
        updated=pd.Timestamp(row['last_update_time'],unit='s',tz='UTC').tz_convert('Asia/Kolkata')
        traded=pd.Timestamp(row['last_trade_time'],unit='s',tz='UTC').tz_convert('Asia/Kolkata')
        price,volume=row['last_trade_price'],row['volume']
        if (isinstance(price,bool) or not isinstance(price,(int,float)) or not math.isfinite(price) or price<=0
                or type(volume) is not int or volume<0 or not 0<=(received-updated).total_seconds()<=2
                or traded>updated or not self.calendar.is_open(traded)):
            raise ValueError('Invalid, stale or off-session tick')
        last=self.previous.get(symbol)
        if last and (updated<last['updated'] or traded<last['traded']):
            raise ValueError('Out-of-order source tick requires reconciliation')
        if last and updated.date()!=last['updated'].date():
            last=None
        if last and volume<last['volume']:
            self.disconnected()
            raise ValueError('Cumulative volume moved backwards')
        self.previous[symbol]=dict(updated=updated,traded=traded,volume=volume)
        if last and volume==last['volume']:
            return
        minute=traded.floor('min')
        key=(symbol,minute.isoformat())
        if self.db.execute('SELECT 1 FROM bars WHERE symbol=? AND minute=?',key).fetchone():
            raise ValueError('Late tick cannot revise an already published minute')
        if key not in self.pending:
            self.pending[key]=dict(symbol=symbol,timestamp=minute.isoformat(),open=price,high=price,low=price,
                close=price,volume=0,ticks=0,status='provisional',source='rupeezy_quote_snapshots',
                issues=['sampled_feed_not_exchange_trade_tape'],generation=self.generation)
        bar=self.pending[key]
        bar.update(high=max(bar['high'],price),low=min(bar['low'],price),close=price,
            ticks=bar['ticks']+1,received_at=received.isoformat())
        if last is None:
            bar['issues']=sorted(set(bar['issues']+['opening_cumulative_volume_unknown']))
        else:
            bar['volume']+=volume-last['volume']
            if traded.floor('min')!=last['traded'].floor('min') and volume-last['volume']!=row.get('last_trade_quantity'):
                bar['issues']=sorted(set(bar['issues']+['volume_crosses_minute_boundary']))

    def flush(self,*,now):
        now=stamp(now)
        ready=[(key,row) for key,row in self.pending.items() if stamp(row['timestamp'])+pd.Timedelta(minutes=1)<=now]
        with self.db:
            for key,row in ready:
                row=dict(row,available_at=now.isoformat())
                self.db.execute('INSERT INTO bars VALUES (?,?,?)',(*key,encoded(row)))
        for key,_ in ready:del self.pending[key]
        return len(ready)

    def reconcile(self,symbol,frame,*,available_at):
        if symbol not in self.symbols:
            raise ValueError('Historical symbol outside frozen universe')
        available=stamp(available_at)
        frame=validate_minutes(frame)
        if (frame.index+pd.Timedelta(minutes=1)>available).any():
            raise ValueError('Unfinished provider candle cannot repair a minute')
        if not frame.index.tz_localize(None).normalize().isin(self.calendar.sessions).all():
            raise ValueError('Historical candle outside verified calendar')
        counts=dict(confirmed=0,repaired=0,backfilled=0)
        with self.db:
            for minute,bar in frame.iterrows():
                if bar.volume%1:
                    raise ValueError('Historical volume must be whole shares')
                key=(symbol,minute.isoformat())
                old=self.db.execute('SELECT payload FROM bars WHERE symbol=? AND minute=?',key).fetchone()
                prior=json.loads(old[0]) if old else self.pending.get(key)
                differs=prior and any(abs(float(prior[k])-float(bar[k]))>1e-8 for k in ('open','high','low','close','volume'))
                if prior and prior['status']=='verified' and differs:
                    raise ValueError('Provider revised already verified history; explicit repair review required')
                action='backfilled' if prior is None else 'repaired' if differs else 'confirmed'
                result=dict(symbol=symbol,timestamp=minute.isoformat(),**bar.to_dict(),status='verified',
                    source='rupeezy_history',available_at=available.isoformat(),issues=[],reconciliation=action,
                    observed=prior.get('observed',prior) if prior and prior['status']!='verified' else (prior or {}).get('observed'))
                self.db.execute('INSERT INTO bars VALUES (?,?,?) ON CONFLICT(symbol,minute) DO UPDATE SET payload=excluded.payload',
                    (*key,encoded(result)))
                counts[action]+=1
        for minute in frame.index:self.pending.pop((symbol,minute.isoformat()),None)
        return counts

    def frame(self,symbol,*,start,end,verified_only=True,asof=None):
        rows=[json.loads(r[0]) for r in self.db.execute('SELECT payload FROM bars WHERE symbol=? AND minute>=? AND minute<? ORDER BY minute',
            (symbol,stamp(start).isoformat(),stamp(end).isoformat()))]
        rows=[r for r in rows if not verified_only or r['status']=='verified']
        if asof is not None:
            rows=[r for r in rows if stamp(r['available_at'])<=stamp(asof)
                and stamp(r['timestamp'])+pd.Timedelta(minutes=1)<=stamp(asof)]
        if not rows:return pd.DataFrame(columns=['open','high','low','close','volume'],index=pd.DatetimeIndex([],tz='Asia/Kolkata',name='timestamp'))
        data=pd.DataFrame(rows).set_index('timestamp')
        data.index=pd.DatetimeIndex(pd.to_datetime(data.index))
        return data[['open','high','low','close','volume']]

    def status(self):
        counts=dict(self.db.execute("SELECT json_extract(payload,'$.status'),count(*) FROM bars GROUP BY json_extract(payload,'$.status')"))
        return dict(counts=counts,pending_minutes=len(self.pending),symbols=len(self.symbols),generation=self.generation)

    def close(self):
        self.db.close()

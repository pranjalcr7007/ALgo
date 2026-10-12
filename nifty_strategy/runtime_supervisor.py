"""Local single-process lease and private heartbeat; no scheduler or order client."""
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import threading
import uuid


class RuntimeLease:
    def __init__(self,root,mode):
        self.root,self.mode=Path(root),mode
        if mode not in {'live-paper','live-shadow','operator-live'}:
            raise ValueError('Supervised market runtime mode required')
        self.fd=None
        self.stop=threading.Event()
        self.mutex=threading.Lock()
        self.error=None
        self.state=dict(run_id=uuid.uuid4().hex,pid=os.getpid(),mode=mode,status='starting',
            broker_orders_sent=None if mode=='operator-live' else 0,real_order_transport=mode=='operator-live',
            quote_events=0,last_valid_quote_at=None)

    def _write(self):
        with self.mutex:
            body={**self.state,'as_of':datetime.now(timezone.utc).isoformat()}
        temporary=self.root/('heartbeat-'+uuid.uuid4().hex+'.tmp')
        try:
            fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w') as stream:
                json.dump(body,stream,allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary,self.root/'heartbeat.local.json')
        finally:
            temporary.unlink(missing_ok=True)

    def _pulse(self):
        while not self.stop.wait(1):
            try:
                self._write()
            except Exception:
                self.error='heartbeat_storage_failed'
                self.stop.set()

    def __enter__(self):
        if self.root.is_symlink():
            raise ValueError('Runtime directory symlink refused')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.fd=os.open(self.root/'market-runtime.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self._write()
        except (OSError,ValueError):
            os.close(self.fd)
            self.fd=None
            raise ValueError('Another market runtime is active or lease storage failed') from None
        self.thread=threading.Thread(target=self._pulse,daemon=True)
        self.thread.start()
        return self

    def update(self,**details):
        if self.error:
            raise ValueError('Heartbeat storage failed; stop the supervised runtime')
        if set(details)-{'status','quote_events','last_valid_quote_at','paper_entry_halt'}:
            raise ValueError('Unsupported heartbeat detail')
        with self.mutex:
            self.state.update(details)
        self._write()

    def __exit__(self,kind,error,traceback):
        self.stop.set()
        self.thread.join(timeout=3)
        try:
            with self.mutex:
                self.state['status']='failed' if kind or self.error else 'stopped'
            self._write()
        finally:
            fcntl.flock(self.fd,fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd=None


def heartbeat_status(path,*,now=None):
    path=Path(path)
    if not path.exists():
        return dict(status='not_started',running=False)
    if path.is_symlink() or path.stat().st_mode&0o077:
        raise ValueError('Private heartbeat file required')
    body=json.loads(path.read_text())
    when=datetime.fromisoformat(body['as_of'])
    current=now or datetime.now(timezone.utc)
    if when.tzinfo is None or current.tzinfo is None:
        raise ValueError('Timezone-aware heartbeat required')
    age=(current-when).total_seconds()
    if not 0<=age<=10:
        if age>=0 and body['status'] in {'stopped','failed'}:
            return {**body,'running':False,'age_seconds':age,'heartbeat_current':False}
        return {**body,'status':'stale_or_future_heartbeat','running':False,'age_seconds':age}
    return {**body,'running':body['status'] in {'starting','observing'},'age_seconds':age,
        'heartbeat_is_not_feed_freshness_or_protection':True}

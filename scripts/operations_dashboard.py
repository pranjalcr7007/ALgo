"""Loopback-only supervised control desk. No live trading endpoint or arbitrary commands."""
import argparse
from contextlib import closing
from datetime import datetime,timezone
import fcntl
import hmac
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.operations_dashboard import newest,read_json,snapshot
from nifty_strategy.runtime_supervisor import heartbeat_status

ASSETS=ROOT/'scripts/operations_dashboard'


class Actions:
    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.Lock()
        self.jobs=[]
        self.worker=None

    def view(self):
        with self.lock:
            return [j.copy() for j in self.jobs[-30:]][::-1]

    def launch(self,action,book=None):
        commands={
            'paper_demo':['scripts/rupeezy_runtime.py','paper-demo'],
            'feed_check':['scripts/rupeezy_runtime.py','live-shadow','--duration','15'],
            'broker_check':['scripts/rupeezy_preflight.py'],
        }
        if action=='halt_paper':
            if not isinstance(book,str) or Path(book).name!=book or not book.endswith('.sqlite3'):
                raise ValueError('Known paper book required')
            path=self.root/'runtime/rupeezy/paper-live'/book
            if path.is_symlink() or not path.is_file():
                raise ValueError('Known paper book required')
            command=['scripts/rupeezy_operator.py','halt-paper-entries','--paper-journal',str(path)]
        elif action in commands:
            command=commands[action]
        else:
            raise ValueError('Unsupported operation')
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError('Another check is running; wait for completion')
            job=dict(id=secrets.token_hex(12),action=action,status='running',
                started_at=datetime.now(timezone.utc).isoformat(),finished_at=None,exit_code=None)
            self.jobs.append(job)
            self.worker=threading.Thread(target=self._run,args=(job,command),daemon=True)
            self.worker.start()
            return job.copy()

    def _run(self,job,command):
        logs=self.root/'runtime/rupeezy/dashboard/jobs'
        logs.mkdir(parents=True,exist_ok=True,mode=0o700)
        try:
            fd=os.open(logs/(job['id']+'.log'),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as stream:
                result=subprocess.run([str(self.root/'.venv/bin/python'),*command],cwd=self.root,
                    stdout=stream,stderr=stream,timeout=180,check=False)
                code=result.returncode
                if code==0 and job['action']=='broker_check':
                    path=newest(self.root/'runtime/rupeezy/preflight','summary.json')
                    result=subprocess.run([str(self.root/'.venv/bin/python'),'scripts/rupeezy_release_check.py',
                        '--preflight',str(path)],cwd=self.root,stdout=stream,stderr=stream,timeout=90,check=False)
                    code=result.returncode
            status='complete' if code==0 else 'release_blocked' if code==2 and job['action']=='broker_check' else 'failed'
        except (OSError,subprocess.TimeoutExpired):
            status,code='failed',None
        with self.lock:
            job.update(status=status,exit_code=code,finished_at=datetime.now(timezone.utc).isoformat())

    def risk_limit(self,fraction):
        if type(fraction) not in {float,int} or fraction not in {.01,.02}:
            raise ValueError('Choose 1% or 2%; no implicit default')
        runtime=self.root/'runtime/rupeezy'
        runtime.mkdir(parents=True,exist_ok=True,mode=0o700)
        fd=os.open(runtime/'market-runtime.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for path in (runtime/'paper-live').glob('*.sqlite3'):
                if path.is_symlink():
                    raise ValueError('Paper journal requires review')
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_session_risk'").fetchone():
                        row=db.execute("SELECT payload FROM paper_session_risk WHERE id='policy'").fetchone()
                        if row and float(json.loads(row[0])['loss_fraction'])!=fraction:
                            raise ValueError('Existing risk policy requires explicit journal migration')
            path=self.root/'config/rupeezy-rollout.json'
            previous=read_json(path)
            audit=runtime/'dashboard'
            audit.mkdir(parents=True,exist_ok=True,mode=0o700)
            with (audit/('risk-review-'+secrets.token_hex(12)+'.json')).open('x') as stream:
                json.dump(dict(as_of=datetime.now(timezone.utc).isoformat(),previous=previous,chosen_fraction=fraction),stream)
                os.fchmod(stream.fileno(),0o600)
            previous['daily_loss_limit_fraction_session_start_nav']=fraction
            previous['daily_loss_control']='explicit_daily_overlay'
            previous['notes']='User-selected supervised Mac and daily loss budget; real order transport remains disabled.'
            temporary=path.with_name('.rupeezy-rollout-'+secrets.token_hex(12)+'.tmp')
            try:
                with temporary.open('x') as stream:
                    json.dump(previous,stream,indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary,path)
            finally:
                temporary.unlink(missing_ok=True)
            return dict(status='risk_setting_saved',fraction=fraction,live_enabled=False)
        except BlockingIOError:
            raise ValueError('Stop the supervised market runner before changing risk settings') from None
        finally:
            os.close(fd)


def make_server(root,port):
    root=Path(root)
    actions=Actions(root)
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def allowed(self):
            expected=f'127.0.0.1:{self.server.server_port}'
            return self.headers.get('Host')==expected

        def send(self,code,body,kind='application/json; charset=utf-8'):
            data=json.dumps(body,allow_nan=False).encode() if isinstance(body,(dict,list)) else body
            self.send_response(code)
            self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.allowed() or self.headers.get('Sec-Fetch-Site')=='cross-site':
                self.send(403,dict(error='Local same-origin access required'))
                return
            route=urlsplit(self.path).path
            try:
                if route=='/api/session':
                    self.send(200,dict(csrf=token))
                elif route=='/api/status':
                    self.send(200,{**snapshot(root),'jobs':actions.view()})
                elif route in {'/','/app.js','/style.css','/lucide.min.js'}:
                    name='index.html' if route=='/' else route[1:]
                    kind={'index.html':'text/html','style.css':'text/css','app.js':'text/javascript','lucide.min.js':'text/javascript'}[name]
                    self.send(200,(ASSETS/name).read_bytes(),kind+'; charset=utf-8')
                else:
                    self.send(404,dict(error='Not found'))
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                self.send(503,dict(error='Status inputs unavailable; inspect the local reports'))

        def do_POST(self):
            expected=f'http://127.0.0.1:{self.server.server_port}'
            if (not self.allowed() or self.headers.get('Origin')!=expected
                    or not hmac.compare_digest(self.headers.get('X-Operator-CSRF',''),token)
                    or self.headers.get('Content-Type')!='application/json'):
                self.send(403,dict(error='Same-origin operator confirmation required'))
                return
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=2048:
                    raise ValueError('Invalid request size')
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict):
                    raise ValueError('Object request required')
                if urlsplit(self.path).path!='/api/action' or body.get('confirmed') is not True:
                    raise ValueError('Confirmed allowlisted action required')
                if body.get('action')=='risk_limit':
                    result=actions.risk_limit(body.get('fraction'))
                else:
                    result=actions.launch(body.get('action'),body.get('book'))
                self.send(202,result)
            except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
                self.send(409,dict(error='Operation refused. Check active jobs, runner state and existing risk policies.'))
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.daemon_threads=True
    return server


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8767)
    parser.add_argument('--background',action='store_true')
    args=parser.parse_args()
    if args.background:
        directory=ROOT/'runtime/rupeezy/dashboard'
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        fd=os.open(directory/'server.log',os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
        with os.fdopen(fd,'a') as log:
            process=subprocess.Popen([sys.executable,__file__,'--port',str(args.port)],cwd=ROOT,
                stdout=log,stderr=log,start_new_session=True)
        print(f'Dashboard process {process.pid}; open http://127.0.0.1:{args.port}/')
        return
    server=make_server(ROOT,args.port)
    print(f'Operator dashboard: http://127.0.0.1:{server.server_port}/',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__=='__main__':
    main()

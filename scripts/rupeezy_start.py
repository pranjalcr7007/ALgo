"""Operator launcher for the feed, history updater and supervised strategy service."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def command(script,*arguments):
    return [str(ROOT/'.venv/bin/python'),str(ROOT/'scripts'/script),*arguments]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true',help='Human terminal only; arms the service after its confirmation')
    parser.add_argument('--duration',type=int,default=21600)
    parser.add_argument('--keep-instruments',action='store_true',help='Reuse already prepared instrument files')
    args=parser.parse_args()
    if args.execute and not sys.stdin.isatty():
        parser.error('Real execution must be started by the operator in an interactive terminal')
    if not 1<=args.duration<=21600:parser.error('Duration must be at most six hours')
    if not args.keep_instruments:
        result=subprocess.run(command('rupeezy_prepare_instruments.py'),cwd=ROOT)
        if result.returncode:return result.returncode
    root=ROOT/'runtime/rupeezy/launch'
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    workers=[];logs=[]
    service=None
    # The foreground service receives terminal SIGINT and drains owned orders.
    signal.signal(signal.SIGINT,lambda *_:None)
    def stop(*_):
        if service and service.poll() is None:service.send_signal(signal.SIGTERM)
    signal.signal(signal.SIGTERM,stop)
    try:
        for script,name in [('rupeezy_quote_bridge.py','quotes'),('rupeezy_refresh_loop.py','history')]:
            fd=os.open(root/(name+'.log'),os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600)
            os.fchmod(fd,0o600)
            log=os.fdopen(fd,'w');logs.append(log)
            workers.append(subprocess.Popen(command(script,'--duration',str(args.duration)),cwd=ROOT,
                stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True))
        print('Feed and observed-history updater started. Service status: http://127.0.0.1:8767/',flush=True)
        arguments=['--refresh-local-manifest','--data-policy','available','--duration',str(args.duration)]
        if args.execute:arguments+=['--execute','--enable-broker-mutations']
        service=subprocess.Popen(command('rupeezy_service.py',*arguments),cwd=ROOT)
        while service.poll() is None:
            try:service.wait(timeout=1)
            except subprocess.TimeoutExpired:
                failed=[p for p in workers if p.poll() is not None]
                if failed:
                    print('A data worker stopped; see runtime/rupeezy/launch logs. Stopping the supervised session.',flush=True)
                    service.send_signal(signal.SIGTERM)
                    service.wait(timeout=60)
                    return 2
        return service.returncode
    finally:
        if service and service.poll() is None:
            service.send_signal(signal.SIGTERM)
            service.wait(timeout=60)
        for worker in workers:
            if worker.poll() is None:worker.send_signal(signal.SIGTERM)
        for worker in workers:
            try:worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.terminate()
                try:worker.wait(timeout=5)
                except subprocess.TimeoutExpired:worker.kill();worker.wait()
        for log in logs:log.close()


if __name__=='__main__':raise SystemExit(main())

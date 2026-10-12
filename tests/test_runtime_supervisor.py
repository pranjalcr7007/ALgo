from datetime import datetime,timedelta
import json

import pytest

from nifty_strategy.runtime_supervisor import RuntimeLease,heartbeat_status


def test_one_market_process_per_root_and_normal_stop(tmp_path):
    with RuntimeLease(tmp_path,'live-shadow') as lease:
        lease.update(status='observing',quote_events=4,last_valid_quote_at='2026-10-08T09:15:00+05:30')
        with pytest.raises(ValueError,match='Another'):
            with RuntimeLease(tmp_path,'live-paper'):
                pass
        report=heartbeat_status(tmp_path/'heartbeat.local.json')
        assert report['running'] and report['quote_events']==4
        assert report['broker_orders_sent']==0 and not report['real_order_transport']
        assert not (tmp_path/'heartbeat.local.json').stat().st_mode&0o077
    report=heartbeat_status(tmp_path/'heartbeat.local.json')
    assert not report['running'] and report['status']=='stopped'
    later=datetime.fromisoformat(report['as_of'])+timedelta(seconds=11)
    old=heartbeat_status(tmp_path/'heartbeat.local.json',now=later)
    assert old['status']=='stopped' and not old['running'] and not old['heartbeat_current']
    with RuntimeLease(tmp_path,'live-paper'):
        pass


def test_crash_records_failure_and_releases_lease(tmp_path):
    with pytest.raises(RuntimeError):
        with RuntimeLease(tmp_path,'live-paper'):
            raise RuntimeError('synthetic crash')
    assert heartbeat_status(tmp_path/'heartbeat.local.json')['status']=='failed'
    with RuntimeLease(tmp_path,'live-shadow'):
        pass


def test_heartbeat_liveness_is_not_market_freshness_and_old_file_is_not_running(tmp_path):
    assert heartbeat_status(tmp_path/'heartbeat.local.json')['status']=='not_started'
    with RuntimeLease(tmp_path,'live-shadow') as lease:
        lease.update(status='observing')
        stored=json.loads((tmp_path/'heartbeat.local.json').read_text())
        later=datetime.fromisoformat(stored['as_of'])+timedelta(seconds=11)
        report=heartbeat_status(tmp_path/'heartbeat.local.json',now=later)
        assert report['status']=='stale_or_future_heartbeat' and not report['running']
        future=datetime.fromisoformat(stored['as_of'])-timedelta(seconds=1)
        assert not heartbeat_status(tmp_path/'heartbeat.local.json',now=future)['running']
        assert heartbeat_status(tmp_path/'heartbeat.local.json')['heartbeat_is_not_feed_freshness_or_protection']


def test_heartbeat_failure_is_not_silently_ignored(tmp_path):
    with RuntimeLease(tmp_path,'live-shadow') as lease:
        lease.error='heartbeat_storage_failed'
        with pytest.raises(ValueError,match='Heartbeat'):
            lease.update(status='observing')
    assert heartbeat_status(tmp_path/'heartbeat.local.json')['status']=='failed'

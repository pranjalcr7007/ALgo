import sys
import json

import pytest

from scripts import rupeezy_service as cli
from tests.test_live_execution import ACCOUNT, CONFIG


@pytest.mark.parametrize('arguments',[
    ['--execute'],['--execute','--enable-broker-mutations'],
    ['--enable-broker-mutations'],['--execute','--enable-broker-mutations','--once'],
])
def test_execute_rejected_before_reading_credentials_without_valid_human_opt_in(monkeypatch,arguments):
    monkeypatch.setattr(sys,'argv',['rupeezy_service.py',*arguments])
    monkeypatch.setattr(sys.stdin,'isatty',lambda:False)
    monkeypatch.setattr(cli,'load_settings',lambda *a:pytest.fail('No credential reads'))
    with pytest.raises(SystemExit) as stopped:cli.main()
    assert stopped.value.code==2


def test_arming_requires_exact_account_bound_confirmation(monkeypatch):
    monkeypatch.setattr(sys.stdin,'isatty',lambda:True)
    with pytest.raises(ValueError,match='not armed'):
        cli.arm_operator(CONFIG,ACCOUNT,input_fn=lambda prompt:'yes')
    cli.arm_operator(CONFIG,ACCOUNT,input_fn=lambda prompt:'START SUPERVISED '+ACCOUNT[:12])


def test_arming_is_not_available_to_noninteractive_process(monkeypatch):
    monkeypatch.setattr(sys.stdin,'isatty',lambda:False)
    with pytest.raises(ValueError,match='interactive'):
        cli.arm_operator(CONFIG,ACCOUNT,input_fn=lambda _:pytest.fail('No prompt'))


def test_startup_failure_records_stage_without_private_exception(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(sys,'argv',['rupeezy_service.py','--once'])
    monkeypatch.setattr(cli,'ROOT',tmp_path)
    config=tmp_path/'config'
    config.mkdir()
    (config/'rupeezy-production.json').write_text(json.dumps({'live_enabled':False,'mode':'paper'}))
    def fail_review(*args):
        raise ValueError('PRIVATE_TOKEN_DO_NOT_LOG')
    monkeypatch.setattr(cli,'private_object',fail_review)
    assert cli.main()==2
    report=json.loads((tmp_path/'runtime/rupeezy/service/status.local.json').read_text())
    assert report['failure_stage']=='review_and_instruments'
    assert report['error_type']=='ValueError'
    assert report['broker_mutations_sent']==0
    assert 'PRIVATE_TOKEN_DO_NOT_LOG' not in json.dumps(report)+capsys.readouterr().out

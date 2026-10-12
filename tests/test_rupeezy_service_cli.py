import sys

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

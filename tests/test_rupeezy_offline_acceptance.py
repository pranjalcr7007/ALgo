import pytest
from scripts.rupeezy_offline_acceptance import summarize,source_digest


@pytest.mark.parametrize('code,changed,body,ok',[
    (0,False,'<testcase/>',True),(1,False,'<testcase/>',False),
    (0,True,'<testcase/>',False),(0,False,'<testcase><skipped/></testcase>',False),
    (0,False,'<testcase><failure/></testcase>',False),(0,False,'',False)])
def test_offline_acceptance_never_grants_live_release(tmp_path,code,changed,body,ok):
    path=tmp_path/'junit.xml';path.write_text('<testsuites><testsuite>'+body+'</testsuite></testsuites>')
    result=summarize(path,code,'before','after' if changed else 'before')
    assert (result['status']=='offline_tests_passed_live_acceptance_pending')==ok
    assert not result['live_ready'] and result['broker_mutations_sent']==0


def test_source_changes_invalidate_recorded_acceptance(tmp_path):
    source=tmp_path/'scripts';source.mkdir()
    path=source/'example.py';path.write_text('value = 1\n')
    before=source_digest(tmp_path)
    path.write_text('value = 2\n')
    assert source_digest(tmp_path)!=before

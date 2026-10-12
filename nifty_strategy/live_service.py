"""Continuous reconciliation/scan loop; read-only unless an operator injects execution."""
from .live_market_data import validate_fresh_manifest
from .live_signals import stamp
from .protection_supervisor import ProtectionSupervisor


class SupervisedStrategyService:
    def __init__(self,coordinator,read_market,read_quotes,*,clock=None,executor=None,entry_halt=None):
        self.coordinator=coordinator
        self.journal=coordinator.journal
        self.supervisor=ProtectionSupervisor(self.journal,coordinator.engine.calendar)
        self.read_market,self.read_quotes=read_market,read_quotes
        self.clock=clock
        self.executor=executor
        self.entry_halt=entry_halt or (lambda:False)

    def cycle(self,client,*,now,draining=False):
        orders=client.request('GET','/trading/orders')
        trades=client.request('GET','/trading/trades')
        gtt=client.request('GET','/trading/orders/gtt')
        safety=self.supervisor.reconcile(orders,trades,gtt,now=now)
        report=dict(as_of=stamp(now).isoformat(),status='supervised_read_only',broker_mutations_sent=0,
            protection=safety,signals=[],entry_permission=False,blockers=[])
        current=lambda:stamp(self.clock() if self.clock else now)
        # Safety reconciliation continues even when data or finance inputs block entries.
        try:
            self.coordinator.on_clock(asof=now)
            quotes=self.read_quotes(current())
            self.coordinator.on_quotes(quotes,asof=current())
            report['quote_status']='observed'
        except (ValueError,OSError,KeyError,TypeError):
            report['quote_status']='unverified'
            report['blockers'].append('current_quote_inputs_unverified')
        if self.executor is not None:
            recovery=self.executor.advance(gttbook=gtt,now=current(),safety_only=True,draining=draining)
            report['execution']=recovery
            report['broker_mutations_sent']=recovery['broker_mutations_sent']
            report['status']='operator_armed_supervised'
            # Do not leave fresh partial fills waiting behind a whole-universe scan.
            if recovery['broker_mutations_sent'] or recovery['blocks_entries'] or draining:
                report['data_status']='scan_deferred_for_owned_order_safety'
                report['blockers'].append(recovery['status'])
                return self._publish(report,current())
        try:
            manifest,frames,availability,when=self.read_market(current())
            validate_fresh_manifest(manifest,now=current())
            report['signals']=self.coordinator.scan(frames['stocks'],frames['etfs'],asof=when,availability=availability)
            partial=self.coordinator.allow_partial_data
            report['data_policy']='available' if partial else 'strict'
            report['data_status']='current_available_sources_qa_passed' if partial else 'current_whole_universe_qa_passed'
            report['skipped_sources']=manifest.get('skipped_sources',[])
            report['skipped_calculations']=self.coordinator.data_omissions
            report['usable_sources']={k:len(v) for k,v in frames.items()}
            report['omitted_source_count']=len(report['skipped_sources'])
            report['omitted_calculation_count']=len(report['skipped_calculations'])
            # The full scan itself can outlast a valid entry window.
            validate_fresh_manifest(manifest,now=current())
        except (ValueError,OSError,KeyError,TypeError):
            report['data_status']=('fresh_usable_inputs_required' if self.coordinator.allow_partial_data
                else 'fresh_qualified_whole_universe_inputs_required')
            report['blockers'].append('current_data_inputs_unverified')
        if safety['steps'] or any(not r['verified'] for r in safety['results']):
            report['blockers'].append('owned_protection_or_fill_reconciliation_required')
        if self.executor is None:
            report['blockers'].append('human_market_hours_acceptance_and_finance_release_required')
        else:
            allowed=(report['data_status'] in {'current_whole_universe_qa_passed','current_available_sources_qa_passed'}
                and report['quote_status']=='observed' and not report['blockers'] and not self.entry_halt())
            execution=self.executor.advance(gttbook=gtt,now=current(),allow_entries=allowed)
            report['execution']=execution
            report['broker_mutations_sent']+=execution['broker_mutations_sent']
            report['entry_permission']=allowed and not execution['blocks_entries']
            if execution['blocks_entries']:report['blockers'].append(execution['status'])
            if self.entry_halt():report['blockers'].append('operator_entry_halt')
        return self._publish(report,current())

    def _publish(self,report,now):
        report['as_of']=stamp(now).isoformat()
        with self.journal.db:
            self.journal.put('live_meta','service_status',report)
        return report

"""User-armed request scheduling; injected transport keeps offline tests isolated."""
from decimal import DecimalException

import pandas as pd

from .live_pretrade import check_request
from .live_signals import stamp
from .protection_supervisor import ProtectionSupervisor, UNCERTAIN
from .rupeezy_readonly import BrokerCheckError
from .rupeezy_events import InstrumentQuoteUnavailable


class OperatorExecutionLoop:
    def __init__(self, coordinator, specs, candidate_context, request_context, transport,
                 *, operator_enabled=False, clock=None, entry_halt=None):
        if operator_enabled is not True:
            raise ValueError('Interactive operator arming required')
        self.coordinator, self.journal = coordinator, coordinator.journal
        self.specs = specs
        self.candidate_context, self.request_context = candidate_context, request_context
        self.transport = transport
        self.clock = clock
        self.entry_halt = entry_halt or (lambda:False)
        self.supervisor = ProtectionSupervisor(self.journal, coordinator.engine.calendar)
        self.prepared_ids = set()
        self.attempts = 0

    def current(self, now):
        return stamp(self.clock() if self.clock else now)

    def _dispatch(self, action, *, now):
        # A daemon must not consume a separate operator's unsigned preview.
        if action['state'] != 'AWAITING_OPERATOR':
            return dict(status='owned_request_reconciliation_required', action_id=action['id'],
                        kind=action['kind'],state=action['state'],broker_mutations_sent=0, blocks_entries=True)
        if action['id'] not in self.prepared_ids:
            return dict(status='preexisting_operator_preview_requires_review', action_id=action['id'],
                        broker_mutations_sent=0, blocks_entries=True)
        calendar, context = self.request_context(action, self.current(now))
        when = self.current(now)
        def validate(request):
            if request['kind']=='entry' and self.entry_halt():
                raise ValueError('Operator entry halt became active before dispatch')
            return check_request(request, self.journal, context, calendar=calendar,
                                 now=self.current(now))
        result = self.journal.execute(action['id'], action['digest'], now=when,
                                      validate=validate, transport=self.transport)
        self.attempts += 1
        return dict(status='request_dispatched_awaiting_broker_evidence', action_id=result['id'],
                    state=result['state'], kind=result['kind'], broker_mutations_sent=1,
                    blocks_entries=True)

    def _cancel(self, action, *, now):
        existing = [a for a in self.journal.rows('live_actions')
                    if a['logical_id'] == 'cancel:' + action['id']]
        if existing:
            cancel = existing[-1]
        else:
            cancel = self.journal.cancellation(action['id'], now=self.current(now))
            self.prepared_ids.add(cancel['id'])
        return self._dispatch(cancel, now=now)

    def _advance(self, *, gttbook, now, allow_entries, safety_only, draining):
        when = self.current(now)
        if not self.coordinator.engine.calendar.is_open(when):
            return dict(status='market_closed_no_dispatch', broker_mutations_sent=0, blocks_entries=True)
        actions = self.journal.rows('live_actions')
        if any(a['state'] in UNCERTAIN for a in actions):
            return dict(status='uncertain_send_or_native_child_requires_reconciliation',
                        broker_mutations_sent=0, blocks_entries=True)

        # Freeze partial entries, including ETF entries, before any other request.
        for action in actions:
            if action['kind'] == 'entry' and action['state'] in {'ACCEPTED', 'PARTIAL'}:
                age = (when - stamp(action['submitted_at'])).total_seconds()
                if draining or action['state'] == 'PARTIAL' or age >= 30:
                    return self._cancel(action, now=when)

        signal = self.coordinator.next_signal(now=when)
        if signal and signal['side'] == 'SELL':
            position = self.journal.get('live_positions', signal['position_id'])
            if not position or not position['quantity']:
                with self.journal.db:
                    row = self.journal.get('live_events', signal['signal_id'])
                    row['state'] = 'NO_REMAINING_OWNED_QUANTITY'
                    self.journal.put('live_events', row['id'], row)
                return dict(status='exit_already_filled', broker_mutations_sent=0, blocks_entries=True)
            if position.get('protection_id') and not position.get('protection_uncertain'):
                groups = [a for a in actions if a['kind'] == 'protect' and a['state'] == 'PROTECTED'
                          and a['position_id'] == position['id']
                          and a['broker_id'] == position['protection_id']]
                if len(groups) != 1:
                    raise ValueError('Exact owned protective group required before exit')
                return self._cancel(groups[0], now=when)

        steps = self.supervisor.plan(now=when)
        for step in steps:
            # An executable exit for an unprotected position takes precedence over
            # installing an OCO that would immediately need cancellation again.
            exiting = (signal and signal['side'] == 'SELL'
                       and signal.get('position_id') == step.get('position_id'))
            if exiting and step['operation'] == 'protect_exact_filled_quantity':
                continue
            if step['operation'] in {'cancel_remaining_entry', 'cancel_remaining_native_exit',
                                      'cancel_and_reconcile_owned_protection'}:
                return self._cancel(self.journal.get('live_actions', step['action_id']), now=when)
            if step['operation'] == 'protect_exact_filled_quantity':
                existing_ids = {a['id'] for a in actions}
                action = self.supervisor.prepare(step, now=when, gttbook=gttbook)
                if action['id'] not in existing_ids:
                    self.prepared_ids.add(action['id'])
                return self._dispatch(action, now=when)
            if step['operation']=='reconcile_owned_exit':
                action=self.journal.get('live_actions',step['action_id'])
                if action['state']=='AWAITING_OPERATOR':
                    return self._dispatch(action,now=when)
            return dict(status=step['operation'], broker_mutations_sent=0, blocks_entries=True)

        if signal and signal['side'] == 'SELL':
            # Exit validation does not depend on entry data QA or a new NAV statement.
            return self._strategy(signal, now=when)
        if safety_only or draining:
            return dict(status='no_protective_request_required', broker_mutations_sent=0, blocks_entries=False)
        if not allow_entries:
            return dict(status='new_entries_halted', broker_mutations_sent=0, blocks_entries=True)
        previews = [a for a in actions if a['state'] == 'AWAITING_OPERATOR']
        if any(a['id'] not in self.prepared_ids for a in previews):
            return dict(status='preexisting_operator_preview_requires_review',broker_mutations_sent=0,blocks_entries=True)
        if signal and previews:
            previous_signals=[a['metadata'].get('signal') for a in previews]
            if all(s is not None and self.coordinator.priority(signal)<self.coordinator.priority(s)
                   for s in previous_signals):
                return self._strategy(signal,now=when)
        for action in previews:
            if action['id'] in self.prepared_ids:
                frozen = action['metadata'].get('signal')
                if frozen and frozen['side'] == 'BUY' and when > stamp(frozen['executable_at']) + pd.Timedelta(seconds=30):
                    self.journal.abandon_preview(action['id'])
                    continue
            return self._dispatch(action, now=when)
        if signal is None:
            return dict(status='no_executable_strategy_signal', broker_mutations_sent=0, blocks_entries=False)
        return self._strategy(signal, now=when)

    def _strategy(self, signal, *, now):
        if signal['symbol'] not in self.specs and signal['side']=='BUY':
            return self.skip_entry(signal,'SKIPPED_UNAVAILABLE_INSTRUMENT_SPEC','candidate_instrument_unavailable_skipped')
        previous = [a for a in self.journal.rows('live_actions') if a['logical_id'] == signal['signal_id']]
        if previous:
            return self._dispatch(previous[-1], now=now)
        if signal['side']=='SELL':
            for action in self.journal.rows('live_actions'):
                if (action['kind']=='protect' and action['position_id']==signal['position_id']
                        and action['state']=='AWAITING_OPERATOR'):
                    self.journal.abandon_preview(action['id'])
        try:
            context = self.candidate_context(signal, self.current(now))
        except InstrumentQuoteUnavailable:
            if signal['side']!='BUY':raise
            return self.skip_entry(signal,'SKIPPED_UNAVAILABLE_CANDIDATE_QUOTE','candidate_quote_unavailable_skipped')
        result = self.coordinator.prepare_next(self.specs, context, now=self.current(now))
        action = result.get('action')
        if action is None:
            if result.get('status')=='no_fundable_executable_quantity' and signal['side']=='BUY':
                return self.skip_entry(signal,'SKIPPED_NO_EXECUTABLE_QUANTITY','candidate_quantity_unavailable_skipped')
            return {**result, 'blocks_entries': True}
        self.prepared_ids.add(action['id'])
        return self._dispatch(action, now=now)

    def skip_entry(self,signal,state,status):
        if signal['side']!='BUY':raise ValueError('Owned exits cannot be skipped as entry candidates')
        with self.journal.db:
            row=self.journal.get('live_events',signal['signal_id'])
            row['state']=state
            self.journal.put('live_events',row['id'],row)
        return dict(status=status,symbol=signal['symbol'],broker_mutations_sent=0,blocks_entries=False)

    def advance(self, *, gttbook, now, allow_entries=False, safety_only=False, draining=False):
        """At most one mutation attempt; rejected/unknown sends are never retried."""
        try:
            result = self._advance(gttbook=gttbook, now=now, allow_entries=allow_entries,
                                   safety_only=safety_only, draining=draining)
        except (BrokerCheckError, ValueError, OSError, KeyError, TypeError, DecimalException):
            # Deliberately keep private responses, paths and credentials out of status.
            result = dict(status='execution_inputs_or_owned_lifecycle_require_attention',
                          broker_mutations_sent=0, blocks_entries=True)
        return {**result, 'dispatch_attempts_total': self.attempts}

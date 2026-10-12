"""Durable paper order boundary. Live routing is intentionally unavailable."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class OrderIntent:
    intent_id: str
    strategy: str
    symbol: str
    side: str
    quantity: int
    limit_price: float
    product: str = "MTF"

    def validate(self):
        if not self.intent_id or len(self.intent_id) > 50:
            raise ValueError("Intent ID must contain 1-50 characters")
        if self.strategy not in {"swing", "etf"} or not self.symbol:
            raise ValueError("Unknown strategy or empty symbol")
        if self.side not in {"BUY", "SELL"} or self.product not in {"MTF", "DELIVERY"}:
            raise ValueError("Unsupported side or product")
        if type(self.quantity) is not int or self.quantity <= 0:
            raise ValueError("Quantity must be a positive integer")
        if not math.isfinite(self.limit_price) or self.limit_price <= 0:
            raise ValueError("Price must be positive and finite")


class PaperOrderJournal:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS orders "
                        "(id TEXT PRIMARY KEY, payload TEXT NOT NULL, "
                        "state TEXT NOT NULL, created_at TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS strategy_state "
                        "(id TEXT PRIMARY KEY, config TEXT NOT NULL, cash_only_since TEXT)")
        self.db.commit()

    def record(self, intent):
        intent.validate()
        payload = json.dumps(asdict(intent), sort_keys=True, allow_nan=False)
        # A transaction serializes duplicate detection across concurrent processes.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.db.execute("SELECT payload, state FROM orders WHERE id=?",
                                       (intent.intent_id,)).fetchone()
            if previous:
                if previous[0] != payload:
                    raise ValueError("Intent ID reused with different order details")
                return previous[1]
            self.db.execute("INSERT INTO orders VALUES (?, ?, ?, ?)",
                            (intent.intent_id, payload, "PAPER_PENDING",
                             datetime.now(timezone.utc).isoformat()))
        return "PAPER_PENDING"

    def etf_funding(self, config, *, nav, observed_at):
        """Persist the tested irreversible NAV threshold; never convert existing loans."""
        if isinstance(nav, bool) or not math.isfinite(nav) or nav <= 0:
            raise ValueError("Real NAV must be positive and reconciled by the caller")
        stamp = datetime.fromisoformat(observed_at)
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("NAV observation needs a timezone-aware timestamp")
        threshold = config['etf_cash_only_nav_threshold']
        reference = config['etf_allocation_reference']
        slots = config['etf_slots']
        if (not math.isfinite(threshold) or threshold <= 0 or not math.isfinite(reference)
                or reference < 1 or type(slots) is not int or slots < 1):
            raise ValueError("Invalid ETF funding policy")
        if config.get('etf_cash_only_allocation_reference', 1) != 1:
            raise ValueError("Cash-only ETF target must remain real NAV divided by slots")
        policy = json.dumps(dict(threshold=threshold, reference=reference, slots=slots,
            transition=config['etf_cash_only_transition']), sort_keys=True, allow_nan=False)
        if config['etf_cash_only_transition'] != 'permanent_new_entries_only_grandfather_existing_mtf':
            raise ValueError("Unsupported ETF threshold transition")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT config, cash_only_since FROM strategy_state WHERE id=?",
                (config['strategy_id'],)).fetchone()
            if row and row[0] != policy:
                raise ValueError("Persisted ETF policy changed; do not reset a funding latch silently")
            since = row[1] if row else None
            if since is None and nav >= threshold:
                since = stamp.astimezone(timezone.utc).isoformat()
            self.db.execute("INSERT INTO strategy_state VALUES (?, ?, ?) "
                            "ON CONFLICT(id) DO UPDATE SET cash_only_since=excluded.cash_only_since",
                (config['strategy_id'], policy, since))
        cash_only = since is not None
        return dict(product='DELIVERY' if cash_only else 'MTF', cash_only=cash_only,
            cash_only_since=since, target_notional=nav*(1 if cash_only else reference)/slots,
            existing_mtf_holdings_action='retain_until_normal_exit')

    def close(self):
        self.db.close()


def swing_quantity(*, nav, available_contribution, margin_fraction,
                   entry_price, stop_price, existing_stop_risk,
                   virtual_capital=2_000_000, cost_reserve=0):
    """Planned-risk sizing only; gaps and live broker margin can be worse."""
    values = (nav, available_contribution, margin_fraction, entry_price,
              stop_price, existing_stop_risk, virtual_capital, cost_reserve)
    if any(not math.isfinite(v) for v in values):
        raise ValueError("Sizing inputs must be finite")
    if not (nav > 0 and virtual_capital > 0 and 0 < margin_fraction <= 1
            and 0 < stop_price < entry_price and existing_stop_risk >= 0
            and available_contribution >= 0 and cost_reserve >= 0):
        raise ValueError("Invalid sizing inputs")
    remaining_risk = max(0, nav * 0.1 - existing_stop_risk)
    risk = min(virtual_capital * 0.024, remaining_risk)
    return max(0, math.floor(min(
        risk / (entry_price - stop_price),
        virtual_capital * 0.4 / entry_price,
        max(0, available_contribution - cost_reserve) / (entry_price * margin_fraction),
    )))


def setup_readiness(config, preflight, *, now=None):
    """Describe setup evidence; never grants order authorization or infers flat holdings."""
    if config.get('mode') != 'paper' or config.get('live_enabled') is not False:
        raise ValueError('Live routing is not implemented; refusing this configuration')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Readiness time must be timezone-aware')
    capital = config['initial_real_capital']
    if not math.isfinite(capital) or capital <= 0:
        raise ValueError('Invalid intended starting capital')
    blockers = []
    try:
        stamp = datetime.fromisoformat(preflight['as_of'])
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError
        age = (now-stamp).total_seconds()
        if not 0 <= age <= 300:
            blockers.append('preflight_snapshot_not_current')
    except (ValueError, KeyError, TypeError):
        blockers.append('preflight_timestamp_invalid')
    checks = preflight.get('checks', {})
    for name in ('authentication', 'instruments', 'funds', 'holdings', 'positions', 'orders', 'quotes', 'sample_margins'):
        if checks.get(name, {}).get('status') != 'ok':
            blockers.append(name+'_not_verified')
    if checks.get('authentication', {}).get('expected_account') is not True:
        blockers.append('expected_account_not_verified')
    for field in ('trading_active', 'mtf_reported'):
        if checks.get('authentication', {}).get(field) is not True:
            blockers.append(field+'_not_reported')
    funds = checks.get('funds', {}).get('nse', {})
    available = funds.get('net_available')
    if (not isinstance(available, (int, float)) or isinstance(available, bool)
            or not math.isfinite(available) or available < 0):
        available = None
        blockers.append('available_funds_not_verified')
    elif available < capital:
        blockers.append('intended_pilot_capital_not_fully_available')
    for name, field in (('positions', 'open_records'), ('holdings', 'records'), ('orders', 'nonterminal_records')):
        count = checks.get(name, {}).get(field)
        if type(count) is not int or count < 0:
            blockers.append(name+'_reconciliation_incomplete')
        elif count:
            blockers.append(name+'_require_ledger_adoption_or_reconciliation')
    if checks.get('sample_margins', {}).get('failed_or_skipped') != 0:
        blockers.append('sample_margin_checks_incomplete')
    return dict(status='paper_setup_only_not_live_ready', live_enabled=False, orders_sent=0,
        intended_starting_capital=capital, broker_available_funds=available,
        intended_capital_shortfall=None if available is None else max(0, capital-available),
        preflight_as_of=preflight.get('as_of'), broker_blockers=sorted(set(blockers)),
        operational_gaps=[
            'Confirm account Trader tariff, financing GST and settlement cutoffs.',
            'Verify master tick/price units and fresh per-order broker margin.',
            'Integrate current candles, verified sessions and market-hours quote freshness.',
            'Adopt actual broker fills/holdings into a separately reconciled real cash/debt ledger; paper ledger is not broker NAV.',
            'Certify integrated completed-bar signals, whole ETF universe and frozen support exits against forward research checks.',
            'Implement real order transport and certify installed partial-fill protection, cancellation and restart reconciliation.',
            'Confirm static-IP/algo permissions, DDPI/MTF and persistent exit behavior.',
            'Complete forward shadow testing and obtain explicit small-pilot live authorization.',
        ],
        note='Available funds are not reconciled NAV. No synthetic NAV observation or funding latch was applied.')

# Rupeezy Operator Launch

Updated 11 October 2026. This handoff describes implemented software. No real
orders, GTTs or cancellations were sent during this update. The live account's
order acceptance and field behaviour have not been demonstrated by offline tests.

## Start

Run in your own interactive terminal from the project directory:

```sh
cd /Users/pranjal007/Documents/ChatGPT/ALgo
.venv/bin/python scripts/rupeezy_start.py --execute
```

The launcher prepares the current instrument map, starts the quote bridge for
all mapped stocks and ETFs, starts the observed-history updater, and opens the
supervised service. It prints the frozen configuration and asks you to type
`START SUPERVISED <account-hash-prefix>` exactly. That confirmation arms only
this process. The configuration file remains bound to the existing journal.

Omitting `--execute` starts the same data processes and read-only scanner.
`--keep-instruments` reuses prepared specifications; the default fetches a fresh
broker master and public tick reference. No additional account-readiness audit
or statement-download job runs as part of the launcher. The execution path
still needs accepted account evidence, current quotes and broker margin responses
to size and submit each particular order.

The existing private login, saved session, reviewed exchange calendar and
opening finance configuration are reused. Expired authentication must be
refreshed through the existing login script. Starting the command on a
non-trading day cannot create strategy orders.

## Strategy And Data Policy

- Intended real capital: INR 100,000. Virtual sizing reference: INR 2,000,000.
- Swing: original technical conditions, maximum 2 ATR stretch, 2.4% virtual
  risk ceiling, 40% virtual position ceiling, 10% shared real-NAV aggregate
  planned stop-risk cap, six-percent stop/target, frozen support break and
  ten-session maximum holding period.
- ETF: Monday reviews, next-session execution, SMA40 with two completed
  confirmations, original monthly stop/trailing rules, `4 * shared real NAV / 6`
  target. At INR 2,000,000 real NAV, new ETF positions become cash-only.
- The instrument's actual broker margin response limits size. Virtual capital
  does not provide cash. Fee estimates and available funds constrain orders.
- `available` is the default service policy. Missing, invalid or unavailable
  data skips its symbol/calculation. A broken competitor does not block another
  valid stock. ETF ranking uses the eligible available subset, so partial-universe
  results are not identical to a complete-universe backtest.
- Indicators retain their required lookbacks and completed-bar rules. No
  synthetic minute, fabricated volume or forward-filled session is introduced.
  Incomplete aggregate candles are not promoted into complete ones.
- Missing held-ETF data does not cause a rotation exit. Available SMA and
  monthly-risk observations can still cause normal exits even when that ETF's
  long ranking window is incomplete. Missing stock data does not remove
  broker-native stop/target protection.
  The ten-session time exit is evaluated independently of market-file availability.
- Signals retain their 30-second entry window. A stale or missing executable
  quote, missing instrument or zero executable quantity skips that entry event
  instead of repeatedly blocking the other candidates. Owned exits continue
  to require real executable quotes and reconciled quantities.

The updater fetches confirmed history continuously at the shared REST rate
limit. It is not a simultaneous refresh of 500 instruments: some signals can
expire before their candles arrive. The full quote feed is separate. Sampled
quotes are not treated as a complete historical candle feed. A Rupeezy overlap
revision is reported and skipped rather than silently rewriting seeded data.

## Instrument Specifications

Generated files:

- `runtime/rupeezy/live/instruments.local.json`: execution specs.
- `runtime/rupeezy/instrument-specs/master.csv`: mapped broker rows for the feed.
- `runtime/rupeezy/instrument-specs/summary.local.json`: coverage and omissions.

The 11 October snapshot mapped 499 stocks and all 43 configured ETFs, for
542/544 configured symbols. DUMMYHEG was absent; HFCL was BE-series rather than
the strategy's EQ-series product. MNC's index and ETF rows are distinguished
by instrument type. The builder reads the configured universe on each run;
it does not hardcode a membership count or adopt every broker-listed stock.

Tokens, ISINs and lot sizes come from Rupeezy. Raw cash ticks are converted from
paise and checked against the public Kite instrument dump for the same exchange
token. This reference does not move execution or market data to Zerodha.
NSE cash DPR fields use 0.01 INR per raw unit; every published quote must have
positive bands containing its bid/ask. No constant percentage band is invented.
The INR 500 candidate fee reserve is an estimate, not a broker charge record.

Sources: [Rupeezy instrument list](https://vortex.rupeezy.in/docs/2.1/instrument-list/),
[quote response](https://vortex.rupeezy.in/docs/2.1/historical/), and
[public tick reference](https://api.kite.trade/instruments/NSE).

## Protective Fill Recovery

The lifecycle uses full broker order/trade books to import real fills once.

1. A broker acknowledgement with a different GTT group ID can be resolved from
   an observed pre-dispatch group list and exactly one new OCO group matching
   the submitted identity, two quantities/prices/triggers and creation window.
   This recovery requires a successful acknowledgement. A timeout is not retried
   or converted into presumed success. The association and evidence hash persist.
2. For a triggered leg, its explicit child order ID remains the first choice.
   Explicit reverse group/leg links, when supplied by the broker, are also accepted.
3. Without a link, recovery requires a saved active-group order-book baseline
   no more than 30 seconds before the trigger, exactly one new matching order,
   a broker-reported GTT/GTD/GTC/OCO origin, the exact identity/quantity/limit,
   and a bounded creation time around the trigger. The entry parent ID is not
   treated as the protective child.
4. Ambiguous matches or an absent broker-origin field still require identification.
   The software does not adopt a similar manual sell. This fallback's live
   usefulness depends on Rupeezy supplying those fields; the published examples
   do not establish that every live response will do so.
5. A partial native exit imports only its fills, cancels the owned remainder,
   and requires the sibling leg and child to become terminal before installing
   replacement protection or submitting another exit. Restart does not duplicate
   fills or resend a previously attempted request.
   Previously reconciled terminal orders remain complete when a new day's
   broker order book omits them; their persisted real fills are retained.

The new-group recovery is a controlled association based on the dispatch
snapshot, not a universal broker-supplied identity guarantee. A concurrent
identical manual GTT within that dispatch window could make ownership uncertain;
avoid placing matching manual protection while the service installs its group.

Sources: [regular orders](https://vortex.rupeezy.in/docs/2.1/regular-order/) and
[GTT response](https://vortex.rupeezy.in/docs/2.1/gtt-order/).

## Observe And Stop

Dashboard: [127.0.0.1:8767](http://127.0.0.1:8767/).

- `runtime/rupeezy/service/status.local.json`: signals, data policy, usable-source
  counts, skipped sources/calculations, entry permission, execution result.
- `runtime/rupeezy/live/owned-orders.sqlite3`: owned orders, real fills, protective
  associations and position quantities.
- `runtime/rupeezy/market-refresh/status.local.json`: per-symbol download result.
- `runtime/rupeezy/launch/quotes.log` and `history.log`: data-worker output.

Ctrl-C stops the foreground service and runs its existing bounded drain before
the launcher stops the data workers. Installed broker GTTs remain at the broker;
stopping the software does not close holdings. The existing `ENTRY_HALT` file
stops new entries while allowing owned protective and exit handling.

## Verification

### 13 October Market-Hours Attempt

The copied environment referenced a Homebrew Python installation absent on this
Mac. It was preserved as `.venv.previous-mac-20261013` and a fresh local Python
3.12 environment installed from the project's declared dependencies, including
the Rupeezy SDK. SDK imports and dependency consistency checks passed.

The bounded read-only launcher stopped at `saved_broker_session`; a separate
read-only session request returned HTTP 401. No strategy cycle completed and no
broker mutations were sent. A fresh operator login is required to resume live
feed observations; this attempt does not establish market-hours readiness.

Startup status now records `failure_stage` and `error_type`, never private
exception messages. Nine focused launcher/CLI tests passed after this change.

### 13 October Refreshed-Session Observation

After the operator supplied a fresh callback, authentication succeeded and the
owner-only saved session was refreshed. The portable OpenSSL trust-store issue
was resolved by selecting the installed certifi CA bundle when no explicit
`SSL_CERT_FILE` is configured. TLS verification remains enabled.

The two-minute full-universe observation subscribed to 542 instruments, received
and stored 18,854 ticks covering all 542, and recorded zero dropped, malformed
or unknown-instrument ticks. The close handshake completed normally. Broker
timestamp age was approximately 0.58 seconds median and 1.02 seconds at p95;
these figures include timestamp granularity and clock skew, not wire latency.

The read-only service completed six cycles with 500 usable stock sources and
32 ETF sources. It generated five ETF rotation candidates for the morning's
execution time; these must not be treated as fresh midday entry instructions.
Per-symbol data gaps remained excluded under the available-data policy.

All observed full-feed DPR fields were zero. The REST full quote samples for
RELIANCE and NIFTYBEES did not include DPR fields. Consequently the quote bridge
published no executable books. This is a real order-preparation blocker, not
an authentication or strategy-scanning failure. Current exchange/broker price
bands must be obtained with verified identity, date and units; no arbitrary
percentage bands or fabricated DPR values were introduced.

The bridge now distinguishes feed capture from executable-quote readiness and
counts missing-band, invalid-book and stale-quote rejections. It returns failure
when no executable quotes were produced. Forty-one focused market-data,
quote-adapter and launcher tests passed. No real orders, GTTs or cancellations
were sent. This run does not establish real fill/protection acceptance.

The broker describes price-range validation in its
[order rejection guidance](https://support.rupeezy.in/support/solutions/articles/21000004875-why-do-orders-get-rejected-).

Focused offline checks cover the partial-data entry path, source integrity,
future/stale bars, ETF subset ranking and exits, order specifications, quote
units, partial fills, unique native-child recovery, mismatched GTT acknowledgement,
restart behaviour, candidate skipping and human-only launch. Broker mutations
in tests use fake transports. No account or backtest performance assertion is
made from these fixtures.

# Owner Pilot Approval

The owner explicitly approved the user-started supervised pilot on 9 October
2026. This decision is recorded in `config/rupeezy-rollout.json` and displayed
separately from runtime readiness in the operations dashboard.

- Intended real capital: INR 100,000.
- Shared virtual sizing reference: INR 2,000,000.
- Original strategy and backtested risk proportions unchanged.
- Estimated fees accepted with a conservative reserve; actual charges can be
  reconciled as the pilot proceeds.
- Final launch and operation remain with the user. No broker mutation was
  sent when this approval was recorded.

There is no further request for owner approval, fee itemization or another MTF
activation. Authorization does not fill missing data, determine unknown loan
principal, associate ambiguous GTT IDs, or complete missing software. Existing
critical pretrade and order-ownership checks remain in force. The full strategy
is not technically launch-ready with the present runtime inputs.

The launch command and remaining software work are documented in
[the supervised execution handoff](rupeezy-supervised-execution.md). Default
transport stays disabled. Approval is bound to the current configuration digest;
it is not silently transferred to a different capital/risk configuration.

# Pi ASSISTANT v1.0 Release Notes

Release date: 2026-05-25
System ID: PI_ASSISTANT_v1.0

## Summary
Pi ASSISTANT v1.0 is the first complete production-ready release focused on operator speed, stable record maintenance, and reliable money transaction handling with correction-first workflows.

## Major Features in v1.0
- Three-zone, keyboard-first operational UI across core workflows.
- CALL/Contact workflow presentation improvements with clearer zone labels and cleaner spacing.
- Zone 3 direct note capture and controlled external paste flow.
- Record Maintenance zone simplification with mirror behavior removed from active operation.
- Reduced Record Maintenance typing jitter by neutralizing mirror redraw paths.
- Money transaction hardening for account and counterparty resolution.
- Type-first transaction workflow support.
- Type-only account matching behavior (category matching intentionally excluded).
- Correct opposite transaction-kind balance impact handling.
- Credit card remaining-credit display when credit limit is present.
- Zone 2 ledger row selection-to-edit in Money workflow.
- RECORD action updates selected transactions in edit mode (no duplicate insert), with balance recalculation.

## Reliability and Data Safety
- SQLite integrity protections retained.
- Money transaction updates recalculate balances for affected accounts.
- Existing single-instance app lock behavior preserved.

## Compatibility
- Canonical runtime file: pi_zero_assistant.py
- Compatibility launcher retained: Pi_Zero_Assistant.py
- Linux/Pi workflow supported in current deployment profile.

## Known Limits (v1.0)
- No integrated release/build automation dashboard (manual ship script workflow is used).
- Money correction workflow currently initiated from Zone 2 row selection (double-click/Enter pattern).

## Recommended Next Milestone (v1.1)
- Add explicit "Load Selected for Edit" button for mouse-only operators.
- Add optional visible edit-mode banner in Money entry zone.
- Add scripted regression checklist execution for routine release validation.

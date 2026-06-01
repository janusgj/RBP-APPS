# Pi ASSISTANT v1.0 Ship Snapshot Plan

Snapshot date: 2026-05-25
Version tag: PI_ASSISTANT_v1.0

## Objective
Create a reproducible, supportable shipping snapshot of the exact validated v1.0 build.

## Snapshot Contents
- Runtime files:
  - Pi_Zero_Assistant.py
  - pi_zero_assistant.py
  - zero_owner_registration.json
- Operational scripts:
  - create_shippable_pa_sd.sh
  - format_backup_drive.sh
  - migrate_aiss_db_via_sd.sh
  - recover_data_from_backup.sh
- Reference docs:
  - RELEASE_NOTES_V1.md
  - SMOKE_TEST_REPORT_V1.md
  - PI_ALAMODE_RE_ASSISTANT_ONE_PAGER.md
- Shipping records location:
  - ship_records/

## Build/Ship Procedure
1. Confirm Python environment and launch path.
2. Run release smoke checks documented in SMOKE_TEST_REPORT_V1.md.
3. Build SD image/package using create_shippable_pa_sd.sh with zero profile defaults.
4. Verify shipping artifacts generated under ship_records/.
5. Attach release notes and smoke report to ship package metadata.

## Verification Checklist
- Launcher opens canonical app path correctly.
- Single-instance lock behavior is intact.
- Money workflow can add and edit transactions from Zone 2.
- Record Maintenance input is stable (no typing jitter regression).
- CALL/Contact zone presentation is readable and operational.

## Recovery/Support Readiness
- Backup drive format script available.
- Migration and recovery scripts present.
- Owner registration file present in snapshot.

## Retention Guidance
- Keep only v1 operationally relevant shipping records and logs.
- Archive superseded records externally if needed for audit.

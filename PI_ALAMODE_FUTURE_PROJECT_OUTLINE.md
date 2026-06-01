# Pi Alamode Future Project Outline

## 1) Product Direction
- Core strategy: role-first and individual-position assistants.
- Keep one shared core engine and add role-specific slices.
- Target outcome: fast daily execution, not feature bloat.

## 2) Product Family Model
- Core Engine (shared):
  - People (peo), Places (pla), Things (ite), Qualifiers
  - Common notes ledger (interaction history)
  - Scheduler/tasks/follow-up
  - Money/account workflows
  - Performance mode + Pi deployment controls
- Role Pack (vertical overlay):
  - Domain tables and qualifiers
  - Domain workflows and screens
  - Domain reports/checklists
  - Domain defaults and policy rules

## 3) Standard Build Pattern (for every new edition)
1. Define role and operator profile.
2. Define top 10 daily workflows.
3. Identify required records and dependencies.
4. Add minimal schema extensions.
5. Build operator-first screens (RECORD/DELETE/NEXT discipline).
6. Add interaction capture (call/email/notes) linked to contacts.
7. Add follow-up automation to scheduler.
8. Validate long-run performance on target Pi hardware.
9. Produce shipping profile and recovery path.
10. Freeze MVP and start measured iteration.

## 4) Pi Alamode Legal Assistant (First New Edition)

### 4.1 Primary User
- Legal assistant/paralegal supporting attorney workflow.

### 4.2 Core Workflows (MVP)
1. New client intake.
2. Conflict-check prep notes.
3. Matter opening and status tracking.
4. Court deadline and reminder management.
5. Call/email interaction logging with instant recall.
6. Follow-up task creation tied to client/matter.
7. Document request checklist tracking.
8. Billing-time capture summary support.
9. Daily priority queue and next actions.
10. End-of-day review and carry-forward.

### 4.3 Legal-Specific Data Additions (MVP)
- matters: matter_id, client_peo_id, matter_number, matter_type, status, opened_at, assigned_to, notes
- matter_events: event_id, matter_id, event_type, due_at, completed_at, priority, notes
- matter_contacts: map peo to matter role (client, opposing, court clerk, witness)
- document_checklist: checklist_id, matter_id, doc_type, requested_at, received_at, status
- time_entries (optional first pass): entry_id, matter_id, peo_id, started_at, minutes, summary

### 4.4 Required Screens (MVP)
- Intake screen
- Matter dashboard
- Deadline/event board
- Interaction capture (call/email/meeting)
- Contact history search + note preview
- Daily command queue

### 4.5 Operator Rules
- Never hide state transitions.
- Every destructive action requires explicit confirmation.
- If record is referenced, show dependency and resolution choices.
- Keep keyboard-first path always available.

## 5) Reusable Slice Architecture
- Slice contract (recommended):
  - initialize_schema()
  - register_qualifiers()
  - register_navigation_actions()
  - register_workspace_screen()
  - register_reports()
- Keep domain slice isolated from base slices.
- Use shared interaction ledger for all slices unless strict compliance requires a dedicated ledger.

## 6) Delivery Roadmap Template

### Phase A: Foundation
- Lock schema conventions.
- Define qualifier strategy.
- Confirm hardware profile and performance defaults.

### Phase B: MVP
- Implement top 5 workflows.
- Add contact-linked interaction capture.
- Add scheduler integration.

### Phase C: Operational Hardening
- Data integrity checks.
- Lock/transaction handling review.
- Recovery/export/import tests.

### Phase D: Edition Packaging
- Branding and title changes.
- Default settings profile.
- Ship script and onboarding script updates.

## 7) Quality Gates for Every Edition
- Workflow gate: top 5 tasks can be completed in under 60 seconds each.
- Data gate: CRUD works with constraints and clear operator feedback.
- Performance gate: no lockups in long idle + burst activity cycles.
- Recovery gate: backup/restore proven on test unit.
- UX gate: operator can recover from mistakes without admin intervention.

## 8) Future Editions Queue (Example)
1. Pi Alamode Legal Assistant (first)
2. Pi Alamode Field Service Assistant
3. Pi Alamode Medical Office Assistant
4. Pi Alamode Property Management Assistant
5. Pi Alamode Solo Founder Assistant

## 9) Documentation Pack Per Edition
- Vision and role brief
- Workflow map
- Data dictionary
- Operator SOP (day-in-the-life)
- Deployment and rollback guide
- Known limits and next milestone

## 10) Contact Record Suggestion (for Copilot Collaboration)
- Name: GitHub Copilot
- Type: Advisor
- Category: Internal
- Email: n/a
- Phone: n/a
- Notes: Strategy and implementation guidance for Pi Alamode roadmap.

---
Use this document as your baseline and clone sections 4-10 for each new role edition.

# Pi Alamode RE Assistant - One Pager

## Purpose
Pi Alamode RE Assistant is a role-first real estate operations assistant for individual agents and support positions. It converts daily communication into structured follow-through, so no lead, listing action, or contract milestone is missed.

## Target User
- Solo Realtor
- Realtor + Assistant pair
- Transaction Coordinator
- Small brokerage operator roles

## Core Value
- Instant contact recall before each call
- Fast logging of calls/emails/notes to shared ledger
- One-click conversion of interaction to follow-up task
- Listing and transaction visibility in one lightweight Pi workflow

## MVP Scope (First Release)
1. Contact and lead pipeline support (via peo + qualifiers)
2. Listing Directory (new directory table + links)
3. Interaction capture (call/email/meeting) with searchable history
4. Follow-up and deadline tracking (scheduler integration)
5. Daily action queue (overdue/today/upcoming)

## Listing Directory (MVP Fields)
- listing_id
- owner_user_id
- address, city, state, zip
- listing_status
- list_price
- beds, baths, sqft
- zillow_url
- mls_url
- local_source_url
- last_checked_at
- notes

## Operator Workflow (Day in the Life)
1. Receive inbound call or message
2. Select contact and review history instantly
3. Record notes and next action
4. Link activity to listing and/or transaction milestone
5. Create follow-up task with due date/time
6. Work daily queue until cleared

## UI Principles
- Keyboard-first operation
- Explicit state changes and confirmations
- No hidden automation for destructive actions
- Fast, readable forms with operator control

## Key Metrics
- Response time to inbound lead
- Follow-up completion rate
- Listing activity cadence
- Deal-stage progression velocity
- Missed-deadline count (target: zero)

## Technical Fit With Current Engine
- Reuses existing peo/notes/scheduler/call slices
- Adds minimal RE-specific descriptors and listing directory
- Preserves shared ledger model for interaction history
- Uses current performance mode and Pi deployment profile

## Phase Plan
### Phase 1 (MVP)
- Listing directory + links
- Contact history search in call workflow
- Follow-up automation from interactions

### Phase 2
- Transaction checklist presets (listing, offer, under contract, closing)
- Production dashboard (pending/closed/forecast)

### Phase 3
- Role presets (Agent, Assistant, Transaction Coordinator)
- Edition packaging and onboarding SOP

## Definition of Done (MVP)
- Top 5 daily tasks completed in under 60 seconds each
- Calls and notes reliably searchable by contact
- Listing links open and are operator-editable
- Follow-up tasks generated and visible in daily queue
- Stable long-run behavior on target Pi profile

# Security Remediation Plan — Real-Life Rivals

## Scope and rules

This is a remediation-only milestone. No Task 9 (game engine), race, AI, notification, or other new
features. Do not replace the custom FastAPI auth with Supabase Auth. Do not delete or recreate the
Supabase database, reset real users or XP, expose secrets, weaken auth to make tests pass, disable
verification, or run destructive migrations against the shared database. Every security fix gets a
regression test. Every DB change gets an Alembic migration. Do not claim a fix works without tests.

## Inspection record (before changes)

- `AGENTS.md`, `tasks/plan.md`, `tasks/todo.md` read. `tasks/todo.md` claims the working tree was clean
  and dev passwords had been removed from source; both claims are currently wrong (see below).
- Backend and frontend structure, auth/session/submission/review/XP/streak/routine/challenge/email
  modules, SQLAlchemy models, Alembic revisions, tests, `render.yaml`, `.env.example`, Docker files
  and GitHub Actions were inspected.
- Git: branch `main`, one uncommitted change — `frontend/package.json` gained
  `allowScripts.esbuild@0.21.5` during dependency installation. That entry is needed for a clean
  npm install on this machine and is left in place, not treated as part of this remediation.
- Environment: no `DATABASE_URL`, `JWT_SECRET_KEY`, SMTP, seed passwords, or test-DB variables are set.
  No local `.env` exists (only `.env.example`). No Supabase credentials were printed or used.
- The shared Supabase database is production data. No connection, rotation, or destructive migration
  will be run here. PostgreSQL concurrency guarantees cannot be proven with SQLite; such tests will
  be written but marked as requiring an isolated Postgres to execute.

## Threat model (summary)

- **Trust boundaries:** HTTP request bodies and query strings; cookies and JWTs; proof URLs and image
  data; SMTP delivery status; environment/config values; database rows written by other users;
  browser URL used to start the SPA.
- **Assets:** seeded and private accounts, session/refresh tokens, reset and verification tokens,
  private group and proof data, XP ledger and leaderboard state, SMTP and DB credentials.
- **Likely abuse:** unauthenticated reset-token theft; replay/rotation abuse; cross-origin reads from a
  sibling host; `javascript:` proof links; forged assignment IDs; double review; XP inflation;
  duplicate streak rows; scripts writing to the live DB.

## Phase A — Account and session security (findings 1–6)

### Finding 1: Forgot-password token leakage
- **Severity:** Critical
- **Affected files:** `backend/app/modules/auth/router.py`, `backend/app/services/email.py`,
  `backend/app/core/config.py`, `backend/tests/`
- **Root cause:** when SMTP is unconfigured (Render marks it optional), `send_email` returns `False`
  and the endpoints return the raw reset/verification token in the JSON body. Response shapes also
  differ for existing vs missing accounts.
- **Proposed fix:** always return one generic message; never place a token in a response or log;
  keep token hashing, single-use marking and expiry; add a small per-IP/per-email rate limit with a
  fail-closed in-process limiter documented as single-instance only; make token consumption an
  atomic conditional update.
- **Database migration requirements:** none (existing token tables and hashes are enough).
- **Tests required:** existing account, unknown account, SMTP off, SMTP exception, no token in body,
  expired token, reused token, rate limit.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 2: Hardcoded seeded-account passwords
- **Severity:** Critical
- **Affected files:** `backend/app/db/seed_private_users.py`, `.env.example`, `render.yaml`,
  `tasks/SECURITY_REMEDIATION_REPORT.md`
- **Root cause:** `DEV_RIVAL1_PASSWORD` / `DEV_RIVAL2_PASSWORD` are committed constants used whenever
  `ENVIRONMENT` is not `production`; existing accounts are skipped, so generated production passwords
  are never applied. The credentials must be treated as compromised.
- **Proposed fix:** remove both constants; require the env vars in every environment (generate a
  random per-boot value only for a local, non-network run and never reuse it); never print passwords;
  document an owner-operated rotation procedure. Do not run rotation here.
- **Database migration requirements:** none (password hashes are data, not schema).
- **Tests required:** missing env vars cause a clear failure; seeded hashes come from env; existing
  accounts are not silently overwritten during a normal boot; no secret appears in logs.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 3: Insecure onboarding password change
- **Severity:** High
- **Affected files:** `backend/app/modules/auth/router.py`, `backend/app/modules/auth/schemas.py`
- **Root cause:** onboarding accepts `new_password` with only a short-lived access token, no current
  password verification and no check of `profile_setup_complete`.
- **Proposed fix:** for a first-time setup allow setting the password once; for any repeat require
  `current_password` verified with Argon2, reject completed onboarding with 409 unless it is an
  explicit authenticated password-change path; validate password length consistently; revoke existing
  sessions after any password change; return 401/403/409 appropriately.
- **Database migration requirements:** none.
- **Tests required:** first onboarding, repeated onboarding, wrong current password, correct current
  password, expired token, unauthenticated request, session invalidation.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 4: Refresh-token and logout inconsistency
- **Severity:** High
- **Affected files:** `backend/app/modules/auth/router.py`, `backend/app/modules/auth/security.py`
- **Root cause:** `_create_session` stores `hash(T)` but login and refresh set the cookie to a newly
  generated `T2`; `hash(T2)` never matches, so refresh 401s and logout cannot revoke the session.
- **Proposed fix:** `_create_session` returns the session and its raw token; write that exact token
  into the cookie. Look up by hash, reject revoked/expired rows, revoke the old session on rotation,
  create one new session, and make logout revoke the active session. Keep `httpOnly`, `secure` in
  production, `SameSite=Lax`, bounded `max_age`. Add replay detection (presented token for a revoked
  session revokes the whole user's session family).
- **Database migration requirements:** none.
- **Tests required:** login, refresh success, old token invalid after rotation, new token works,
  logout revokes, reuse after logout fails, expired token, concurrent refresh.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 5: Insecure CORS configuration
- **Severity:** High
- **Affected files:** `backend/app/main.py`, `backend/app/core/config.py`, `render.yaml`,
  `.env.example`, `backend/tests/`
- **Root cause:** `CORS_ORIGINS="*"` with `allow_credentials=True`; Starlette reflects the requesting
  origin, so any same-site sibling origin can read authenticated responses.
- **Proposed fix:** build a strict allowlist from `FRONTEND_URL` plus explicit `CORS_ORIGINS`; treat
  `*` as invalid when credentials are enabled; allow localhost dev origins only when `ENVIRONMENT`
  is not production; keep credentials enabled only for the allowlisted origins.
- **Database migration requirements:** none.
- **Tests required:** allowed local origin, allowed production origin, disallowed origin, wildcard
  rejection, cookie-based authenticated request.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 6: Unsafe proof URLs
- **Severity:** High
- **Affected files:** `backend/app/modules/submission/router.py` (or a new validation helper),
  `frontend/src/components/ProofPreviewModal.tsx`, `backend/tests/`
- **Root cause:** backend accepts any non-empty `proof_url`; React 18 renders `javascript:` URLs as
  links (only warns), enabling stored XSS.
- **Proposed fix:** validate at both boundaries; allow only `http:`/`https:` for links and validated
  `data:image/(png|jpeg|gif|webp);base64,` values for the current photo workflow; reject
  `javascript:`, `vbscript:`, HTML data URLs and malformed URLs; render rejected URLs as plain text;
  never use `dangerouslySetInnerHTML`.
- **Database migration requirements:** none for validation; object storage is Phase C (Finding 13).
- **Tests required:** HTTPS, HTTP, JavaScript, VBScript, HTML data URL, valid image data URL,
  malformed URL, and a React render check.
- **Verification result:** Pending
- **Completion status:** Pending

## Phase B — Submission, review and XP integrity (findings 7–12)

### Finding 7: Assignment ownership and duplicate submissions
- **Severity:** Critical
- **Affected files:** `backend/app/modules/submission/router.py`, `backend/app/models/submission.py`,
  new Alembic revision
- **Root cause:** explicit `assignment_id` is not checked against the caller; no per-assignment
  uniqueness; `attempt_number` hardcoded to 1.
- **Proposed fix:** verify assignment owner, challenge match and active status; add a unique key on
  `(assignment_id, user_id)` if retries are not modeled, otherwise model attempts explicitly. One
  assignment pays its XP at most once.
- **Database migration requirements:** reconcile duplicate rows, report them, then add the unique
  constraint in a new migration. No cleanup without owner approval.
- **Tests required:** owner submits, foreign assignment rejected, repeat, concurrent repeat, wrong
  challenge/assignment pair, retry behavior.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 8: Conflicting concurrent reviews
- **Severity:** Critical
- **Affected files:** `backend/app/modules/submission/router.py`,
  `backend/app/models/verification_review.py`, new Alembic revision
- **Root cause:** no unique key on `submission_id` and no row lock; approval and rejection can both
  pass the "already reviewed" check.
- **Proposed fix:** unique key on `submission_id`, `SELECT ... FOR UPDATE` on the submission inside
  one transaction; first decision wins; 409 on a second review; self-review stays forbidden; update
  submission, review, assignment, ledger and balance transactionally via `award_xp`.
- **Database migration requirements:** reconcile existing duplicate reviews (report, no silent
  deletion), then add the unique constraint.
- **Tests required:** approve, reject, duplicate approve, approve→reject, reject→approve, concurrent
  conflict, self-review, unauthorized reviewer.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 9: Concurrent XP award races
- **Severity:** Critical
- **Affected files:** `backend/app/modules/game/services/xp_service.py`,
  `backend/app/modules/submission/router.py`
- **Root cause:** unlocked ORM read-modify-write on `lifetime_xp`/`season_xp`; duplicate ledger insert
  can raise `IntegrityError` and 500.
- **Proposed fix:** rely on the existing unique ledger key; atomic SQL increment; duplicate insert
  handled as a no-op returning the existing transaction; one transaction for ledger and balance;
  no HTTP 500 for a normal duplicate.
- **Database migration requirements:** existing `uq_xp_transaction_source` is sufficient; no new
  migration unless a data issue is found.
- **Tests required:** single award, duplicate, two simultaneous awards, same-user concurrency,
  rollback, ledger/balance consistency.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 10: Concurrent streak-row creation
- **Severity:** High
- **Affected files:** `backend/app/modules/game/services/streak_service.py`,
  `backend/app/models/streak.py`, new Alembic revision
- **Root cause:** locked read missing and no unique key on `(user_id, group_id)`; two approvals insert
  duplicate rows and later reads raise `MultipleResultsFound`.
- **Proposed fix:** report and reconcile existing duplicates, add the unique constraint, use a
  race-safe create (unique violation → re-read with lock), compute the day from the user's timezone
  in both routine and group streak paths.
- **Database migration requirements:** duplicate report then unique constraint migration.
- **Tests required:** first, consecutive, missed day, concurrent first, duplicate prevention, UTC and
  non-UTC.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 11: Pending-review status mismatch
- **Severity:** High
- **Affected files:** `backend/app/modules/group/router.py`, `backend/app/modules/submission/router.py`,
  new shared status constants module
- **Root cause:** the query filters `"submitted"` while submissions are stored as `"PENDING_REVIEW"`.
- **Proposed fix:** one shared status enum/constants used in creation, filtering, review and
  serialization.
- **Database migration requirements:** none.
- **Tests required:** pending shown, approved/rejected hidden, group authorization still enforced.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 12: Daily routines pay XP only once
- **Severity:** High
- **Affected files:** `backend/app/modules/routine/service.py`, `backend/app/modules/routine/router.py`
- **Root cause:** `was_completed` uses the stored boolean, not the user's local calendar date; UTC
  date is used for the ledger key.
- **Proposed fix:** derive completion from `last_completed_on == today_in_user_timezone`; serialize
  the same way; keep the day in the ledger key; keep streak updates consistent.
- **Database migration requirements:** none.
- **Tests required:** first today, duplicate today, next day, timezone boundary, ledger idempotency.
- **Verification result:** Pending
- **Completion status:** Pending

## Phase C — Proof uploads and workflows (findings 13–15)

### Finding 13: Photo proof upload is broken
- **Severity:** High
- **Affected files:** `backend/app/modules/submission/router.py`, `backend/app/models/submission.py`,
  `frontend/src/components/Dashboard.tsx`; storage config
- **Root cause:** base64 image in a `VARCHAR(1024)` column; `/api/objects/{id}` does not exist and
  the SPA fallback answers it with HTML.
- **Proposed fix:** identify the provider; if none is configured, document the required env vars and
  do not claim upload works. Store only a short object key, use short-lived signed URLs with an
  authorization check, validate MIME/size, keep proof private, remove the broken endpoint. Provider
  abstraction only if more than one provider is actually needed.
- **Database migration requirements:** a storage-key/proof-metadata column may be needed; no data
  migration without approval.
- **Tests required:** MIME/size validation, signed URL authorization, private access, malformed key,
  upload failure handling.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 14: Verification and reset email links
- **Severity:** High
- **Affected files:** `frontend/src/App.tsx`, `backend/app/services/email.py`
- **Root cause:** SPA ignores `location.pathname`/`search`, so deep links land on the marketing view.
- **Proposed fix:** read path and query on mount, route to verify/reset views, extract tokens safely,
  no console logging of tokens, handle invalid/expired/used tokens, support refresh/direct navigation.
- **Database migration requirements:** none.
- **Tests required:** direct links, refresh, valid/expired tokens, reuse, unknown route; frontend test
  harness needed (none exists yet).
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 15: UI-created challenges cannot complete the proof flow
- **Severity:** High
- **Affected files:** `frontend/src/components/Dashboard.tsx`,
  `backend/app/modules/challenge/router.py`, assignment/submission services
- **Root cause:** challenge creation creates no assignment, and the UI sends only `challenge_id`.
- **Proposed fix:** create assignments during publish/assignment through an authorized operation;
  send the correct assignment id; never trust a client-supplied id without checking ownership.
- **Database migration requirements:** none expected.
- **Tests required:** create → publish → assign → submit → pending → approve → XP; rejection;
  unauthorized access.
- **Verification result:** Pending
- **Completion status:** Pending

## Phase D — Testing, CI, achievements, authorization, timezone (findings 16–20)

### Finding 16: Verification script mutates the live database
- **Severity:** Critical
- **Affected files:** `backend/tests/verify_master_task.py`, `README.md`
- **Root cause:** hardcodes `127.0.0.1:8000`, which uses the shared Supabase DB, and never cleans up.
- **Proposed fix:** require `ALLOW_MUTATING_VERIFY=1` and an explicit `TEST_DATABASE_URL`; default to
  refusing mutation; never fall back to production; add teardown; ordinary `pytest` must not mutate
  production data.
- **Database migration requirements:** none.
- **Tests required:** script refuses without the gate, refuses a production-looking URL, cleanup runs.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 17: CI gives misleading results
- **Severity:** High
- **Affected files:** `.github/workflows/ci.yml`, `backend/pytest.ini`, `backend/requirements.txt`,
  `backend/tests/`
- **Root cause:** no `DATABASE_URL` at import time, skipped SPA tests because `dist/` is gitignored,
  no `tzdata`, no migration validation.
- **Proposed fix:** dummy DB URL for import-only tests, build frontend before backend tests, remove
  `skipUnless`, add `tzdata`, run migration upgrade/downgrade against an isolated Postgres where
  available, report executed/skipped counts truthfully.
- **Database migration requirements:** none.
- **Tests required:** clean CI-like run; report actual counts.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 18: Achievements are never unlocked
- **Severity:** Medium
- **Affected files:** `backend/app/modules/game/services/achievement_service.py`,
  `backend/app/modules/game/router.py`, routine/review/XP paths
- **Root cause:** no caller of `check_and_unlock_achievements`; `ROUTINE_MASTER` is a stub; triggers
  are never emitted.
- **Proposed fix:** wire checks after committed events, implement existing conditions, keep unlock
  and reward idempotent/transactional. No new achievement mechanics.
- **Database migration requirements:** none.
- **Tests required:** each existing condition, not-met, met, duplicate event, concurrent unlock,
  one reward only.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 19: Challenge ownership checks are missing
- **Severity:** High
- **Affected files:** `backend/app/modules/challenge/router.py`, `backend/app/modules/challenge/service.py`
- **Root cause:** publish and assign skip the `assert_can_edit` helper used by edit/delete; users can
  self-assign to gain review rights.
- **Proposed fix:** reuse the helper for publish and assign; check group membership/role explicitly;
  keep admin permissions explicit.
- **Database migration requirements:** none.
- **Tests required:** owner/non-owner publish, owner/non-owner assign, group member, admin,
  cross-group access.
- **Verification result:** Pending
- **Completion status:** Pending

### Finding 20: Timezone dependency missing
- **Severity:** Medium
- **Affected files:** `backend/requirements.txt`, `backend/app/modules/game/services/streak_service.py`,
  `backend/app/modules/routine/service.py`
- **Root cause:** no `tzdata` for Windows; two different "today" implementations (UTC vs user zone).
- **Proposed fix:** add `tzdata`; one shared timezone-aware date helper; validate timezone names and
  fall back safely; avoid naive/aware datetime comparisons.
- **Database migration requirements:** none.
- **Tests required:** UTC, Asia/Kolkata, rollover, DST, missing/invalid timezone.
- **Verification result:** Pending
- **Completion status:** Pending

## Phase E/F — Additional findings and full regression

Review and fix or document: `is_active`/`email_verified` on session validation, session revocation on
password change/reset, JWT secret in every environment, frontend refresh and logout, CSRF posture,
Vite proxy, dashboard error handling, Routines data loading, Alembic downgrade data loss, indexes,
verification scripts that silently skip, Docker port mapping, environment validation, debug output,
secret logging, unused services and N+1 queries. Finish with full regression, security review and a
deployment-readiness verdict.

## Migration safety

Inspect revision history and live schema before each migration; check for duplicate or invalid rows;
report reconciliation needs and wait for approval; test upgrade and downgrade against isolated
PostgreSQL; preserve XP history, reviews, users, groups and submissions. Do not run destructive
migrations against Supabase without explicit approval.

## Verification and checkpoints

- Each phase: inspect → explain root cause → smallest safe fix → regression tests → run tests →
  inspect diff → update `SECURITY_REMEDIATION_PROGRESS.md` → report → next phase.
- Backend command with a safe dummy URL:
  `DATABASE_URL=postgresql+psycopg2://u:p@localhost:5432/db python -m pytest -q`
- Frontend command: `npm run build`; browser checks where a real browser is available.
- Never skip a failing test; fix the cause. Never weaken a security check to get green.

## Open items requiring the owner

- Rotate seeded passwords (`python -m app.db.rotate_seeded_passwords`) with values set in the
  deployment environment. Not executed here.
- Configure SMTP, `JWT_SECRET_KEY`, `CORS_ORIGINS`/`FRONTEND_URL`, and private proof storage.
- Approve any migration that needs historical-data reconciliation.
- Supply isolated PostgreSQL for concurrency tests and verify the production deployment.

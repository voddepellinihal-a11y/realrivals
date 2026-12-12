# Plan Execution Report — `plan.txt` (Real-Life Rivals)

This report maps the attached eight-phase plan to evidence in this environment.
No credentials were printed or invented. No production data was touched, no
migration was applied to Supabase, and nothing was deployed.

## Checkpoint 0 — Environment Readiness Gate: **BLOCKED**

Pass criteria require an isolated test database, configured SMTP/email
provider, rotated production JWT secret, and baseline probes against a
non-production environment.

Evidence in this environment:

- No `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET_KEY`, SMTP variables,
  seed-password variables, or storage variables are set (names checked only).
- Docker/PostgreSQL is not installed here, so an isolated PostgreSQL test
  database could not be created.
- Baseline probe code was verified locally with a throwaway SQLite database
  and a local-only JWT value: `GET /` → 200, `GET /health` →
  `{"status":"ok"}`, `GET /health/ready` →
  `{"status":"ready","database":"connected"}`. This proves the endpoints,
  not production environment readiness.

Owner actions required: provide an isolated PostgreSQL test database, SMTP or
email-provider credentials plus sender/frontend URL, rotate the production JWT
secret, and rotate the seeded-account passwords.

## Phase 1 / Checkpoint 1 — Account and Session Security: **CODE PASS, CONFIG PENDING**

Implemented and regression-tested in the previous remediation milestone:
generic forgot-password/verification responses with no token in any response
body or log, rate limiting, atomic single-use tokens, env-only seed passwords,
onboarding re-authentication via `/auth/change-password`, consistent
refresh-token storage with rotation/replay revocation and logout revocation,
explicit CORS allowlist with wildcard rejection, and backend + frontend proof
URL allowlists.

Remaining for a full gate pass: production values for `JWT_SECRET_KEY`,
`CORS_ORIGINS`/`FRONTEND_URL`, SMTP, and seeded-password rotation.

## Phase 2 / Checkpoint 2 — Data and Reward Integrity: **CODE PASS, LIVE POSTGRES PENDING**

Implemented and tested: assignment ownership checks, one submission per
assignment/user (migration 0017), shared pending-review status, locked
single-winner peer review with unique review constraint (migration 0018),
atomic SQL-side XP increments with idempotent ledger handling, unique
concurrency-safe streak rows (migration 0019), and daily routines evaluated
by the user's local date.

SQLite concurrency tests cannot prove PostgreSQL `FOR UPDATE` and
unique-violation behavior. Applying 0017–0019 and re-running the concurrency
tests against isolated PostgreSQL remains an owner action.

## Phase 3 / Checkpoint 3 — Core Workflow Reliability: **BLOCKED ON PHOTO STORAGE**

Passing: verification/reset deep links open the correct SPA screens, and
UI-created challenges receive a creator assignment so proof submission/viewing
works. Routines view loads from the server.

Blocked: private object storage is not configured (`STORAGE_*` variables are
unset). The broken `/upload-url` endpoint was removed and oversized base64
proofs now fail deliberately with HTTP 413 instead of a database 500. Photo
upload must not be claimed working until a provider is configured and an
integration test succeeds, so Checkpoint 3 does not pass yet.

## Phase 4 / Checkpoint 4 — Safe Testing, CI, Ownership: **LOCAL PASS, GITHUB CI NOT RUN**

Implemented: mutating verification scripts refuse to run without
`ALLOW_MUTATING_VERIFY=1` and an isolated `TEST_DATABASE_URL` (Supabase/shared
URLs are refused); CI builds the frontend before backend tests, runs backend
pytest and frontend Vitest with no `skipUnless` SPA skips, and validates
migration SQL offline; challenge publish/assign enforce creator ownership;
achievements are wired to verified events; timezone handling uses one shared
helper plus `tzdata`.

Not verifiable here: a live GitHub Actions run (no push was made; git author
identity is not configured) and Docker/Render runtime parity (Docker is not
installed here).

## Phase 5 / Checkpoint 5 — Trust-First Release Gate: **NOT YET PASSING**

Closed in code: active/verified-account checks on the session path, session
revocation on password change/reset, frontend refresh and logout, visible
dashboard errors, Routines data loading, Docker port alignment, honest
`[SKIP]` reporting in verification scripts, and no-DELETE downgrade behavior
(the 0016 downgrade refuses instead of deleting XP history; the new 0017–0019
migrations report duplicates and delete nothing).

Fixed in this follow-up: N+1 user lookups in the group pending-review feed,
the challenge-submissions list, and challenge opponent serialization are now
bulk loads. A query-count regression test proves the pending-review feed
issues one user SELECT for three submitters (previously four).

Still blocking Checkpoint 5: private photo storage, live isolated-PostgreSQL
migration/concurrency verification, a staging end-to-end run including photo
proof, and a live GitHub Actions run.

## Phases 6–8 — **NOT STARTED (by design)**

The plan forbids starting the dopamine/game-engine, habit-architecture, and
launch phases before Checkpoint 5 passes. Because Checkpoint 5 has not
passed, no Task 9/game-engine, Tiny Mode, Streak Shield, race/WebSocket, AI
challenge, notification, admin, or deployment work was started.

## Verification executed for this follow-up

- Backend: `python -m pytest -q` — **184 passed, 0 failed** (includes the new
  N+1 query-count test).
- Frontend: `npm test` — **9 passed**; `npm run build` — passed.
- Alembic: `heads` = 0019; `upgrade head --sql` emits the three new unique
  constraints offline. No live upgrade/downgrade was run.
- Health probes (local SQLite only): `/`, `/health`, `/health/ready` → 200.
- Migration audit: no `DELETE FROM`/`TRUNCATE` in any revision downgrade.

## Next owner actions (in order)

1. Set git author identity and commit/push so GitHub Actions can run.
2. Provide an isolated PostgreSQL test database; run `alembic upgrade head`,
   then downgrade/upgrade checks, then the backend suite against it.
3. Rotate seeded passwords (`python -m app.db.rotate_seeded_passwords`) with
   deployment values; set strong `JWT_SECRET_KEY`, explicit `CORS_ORIGINS`,
   `FRONTEND_URL`, and SMTP credentials.
4. Configure private S3-compatible storage and integration-test photo upload
   plus signed-URL retrieval before enabling it.
5. Run `verify_master_task.py` only with `ALLOW_MUTATING_VERIFY=1` and the
   isolated test database, then re-evaluate Checkpoint 5.

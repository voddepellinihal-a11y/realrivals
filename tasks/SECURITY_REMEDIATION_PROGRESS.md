# Security Remediation Progress

Status values: Pending | In progress | Passing | Blocked | Not applicable.

## Initial state

- Repository inspected: yes. `AGENTS.md`, `tasks/plan.md`, `tasks/todo.md`, source, models,
  migrations, config, tests, Git status and environment presence checked.
- Uncommitted change found before remediation: `frontend/package.json` `allowScripts.esbuild@0.21.5`
  from dependency installation. Left in place; unrelated to this milestone.
- No `DATABASE_URL`, JWT secret, SMTP, seed passwords, or test-DB URL are set here. No local `.env`.
- Shared Supabase DB treated as production: no connection, rotation, or destructive migration run.
- Test baseline (local, dummy SQLite URL, before fixes): 122 passed, 7 failed (missing `tzdata`).

## Phase A — Account and session security (findings 1–6)

| Finding | Status | Tests | Notes |
| --- | --- | --- | --- |
| 1. Forgot-password token leakage | Passing | 7 new tests | Generic responses, no token in body/log, rate limit, atomic single-use, sessions revoked on reset |
| 2. Hardcoded seeded-account passwords | Passing | 4 new + 5 updated | Constants removed; env-only; no default passwords; existing accounts never overwritten |
| 3. Insecure onboarding password change | Passing | 3 new | Repeat onboarding 409; new `/auth/change-password` requires current password; sessions revoked |
| 4. Refresh-token and logout inconsistency | Passing | 4 new | One raw token per session in cookie; conditional rotation; replay revokes family; logout revokes |
| 5. Insecure CORS configuration | Passing | 2 new + 2 updated | Wildcard rejected; explicit allowlist from `CORS_ORIGINS` + `FRONTEND_URL` |
| 6. Unsafe proof URLs | Passing | 7 new (Python + Vitest) | Backend and frontend allowlists; unsafe values rendered as text |

Checkpoint: Passing for Phase A. New focused suite 21 tests passed; full backend suite 143 passed,
7 failed (pre-existing `tzdata` issue, tracked under Finding 20 / Phase D). Frontend `npm test`
4 passed and `npm run build` succeeded. Diff inspected; `app.main` imports with a dummy DB URL.
Existing tests that asserted the old insecure behaviour were updated, not skipped.

## Phase B — Submission, review and XP integrity (findings 7–12)

| Finding | Status | Tests | Notes |
| --- | --- | --- | --- |
| 7. Assignment ownership and duplicate submissions | Passing | 4 new | `load_owned_assignment` owner/challenge/status checks; unique `(assignment_id, user_id)` in migration 0017 |
| 8. Conflicting concurrent reviews | Passing | 1 new | Locked submission, status check, unique review migration 0018, 409 on integrity failure, one transaction |
| 9. Concurrent XP award races | Passing | 2 new + updated unit | SQL-side increment; no-op on duplicate ledger key; `commit=False` for review transaction |
| 10. Concurrent streak-row creation | Passing | 1 new | Locked read, savepoint insert, unique `(user_id, group_id)` migration 0019, shared timezone day |
| 11. Pending-review status mismatch | Passing | 1 new | Shared `status.py` constants used by group query and submission writes |
| 12. Daily routines pay XP only once | Passing | 2 new + updated | Daily completion from `last_completed_on` in user's local date; serializer resets each day |

Checkpoint: Phase B passing. Focused suite 11 tests passed; full backend suite 161 passed,
0 failed, 0 skipped. `alembic heads` = 0019; `alembic upgrade head --sql` emits all three new
constraints. Live duplicate checks are in the migrations and refuse to delete rows. PostgreSQL
concurrency and live migration execution still need an isolated Postgres (owner action).

## Phase C — Proof uploads and workflows (findings 13–15)

| Finding | Status | Tests | Notes |
| --- | --- | --- | --- |
| 13. Photo proof upload broken | Partially fixed | 2 new | Broken `/upload-url` removed; oversized base64 returns 413 instead of 500; private storage still needs owner config |
| 14. Email verification/reset deep links | Passing | 3 new Vitest | SPA reads path/query on mount; token never logged |
| 15. UI-created challenge proof flow | Passing | 1 new | Challenge creation creates the creator's assignment so submit/view work |

Checkpoint: Phase C code passing, with one external blocker. Backend 164 passed, 0 failed;
frontend 7 passed; build succeeded. Photo upload is intentionally disabled until private object
storage is configured and integration-tested by the owner.

## Phase D — CI, achievements, authorization, timezone (findings 16–20)

| Finding | Status | Tests | Notes |
| --- | --- | --- | --- |
| 16. Verification script mutates live DB | Passing | 3 new | Gate + isolated DSN required; Supabase URL refused |
| 17. CI misleading results | Passing | 1 new | Dummy DB URL, frontend build + tests, migration SQL check, no `skipUnless` |
| 18. Achievements never unlock | Passing | 5 new | Conditions implemented; checks wired after review/routine commits; idempotent |
| 19. Challenge ownership checks missing | Passing | 2 new | `assert_can_edit` used by publish and assign |
| 20. Timezone dependency missing | Passing | 2 new | `tzdata` added; one shared date helper; invalid zones fall back to UTC |

Checkpoint: Phase D code passing. Full backend suite 177 passed, 0 failed, 0 skipped.
CI configuration itself cannot be executed locally; the migration SQL check was run manually.
Concurrency guarantees still need isolated PostgreSQL (owner action).

## Phase E — Additional audit findings

| Item | Status | Notes |
| --- | --- | --- |
| `is_active` / `email_verified` checked on session path | Fixed | Login, refresh and `get_current_user` |
| Password change / reset revokes sessions | Fixed | Both paths revoke active sessions |
| JWT secret in every deployed environment | Fixed | Published dev constant replaced by per-process random key |
| Frontend refresh available and used | Fixed | `api()` refreshes once on 401 |
| Logout available in UI | Fixed | Dashboard header button calls `/auth/logout` |
| CSRF posture reviewed | Documented | `SameSite=Lax`, no tokens in localStorage |
| Vite dev proxy | Fixed | All API prefixes proxied to 127.0.0.1:8000 |
| Dashboard API errors visible | Fixed | Initial load and refresh no longer swallow failures |
| Routines view loads data | Fixed | Fetches `/routines` on entering the view |
| Alembic downgrade preserves XP history | Fixed | 0016 downgrade refuses instead of deleting |
| Indexes for frequent queries | Not applicable | 4–15 users/group; unique constraints already add indexes |
| Verify scripts report skips honestly | Fixed | `verify_render_runtime.py` prints `[SKIP]` |
| Docker port mapping | Fixed | `5173:80` for nginx |
| Environment validation / no debug output / no secret logging | Fixed | Wildcard CORS rejected; seed errors log type only |
| Unused services and N+1 queries | Fixed | Redis still unused; group pending feed, challenge-submissions list, and challenge opponents now bulk-load users (query-count test added in plan follow-up) |

Checkpoint: Passing. 184 backend tests, 9 frontend tests, build clean.

## Phase F — Final regression and deployment readiness

| Item | Status | Notes |
| --- | --- | --- |
| Full backend suite with safe DB URL | Passing | 184 passed, 0 failed, 0 skipped |
| Frontend production build | Passing | `npm test` 9 passed; `npm run build` succeeded |
| Migration upgrade/downgrade on isolated Postgres | Blocked | Requires owner-provided DB; offline SQL verified |
| Security review of diff | Passing | `git diff --check` clean; npm audit dev-only deferral documented |
| Deployment readiness verdict | CONDITIONALLY READY | Owner config and isolated-Postgres verification remain |

Note: no commits were made. Git has no configured author identity; the owner must set one before
committing this work.

## Log

- Initial inspection and plan created; no application code changed yet.
- Phase A implemented and verified. Files changed: `backend/app/core/config.py`,
  `backend/app/db/seed_private_users.py`, `backend/app/modules/auth/router.py`,
  `backend/app/modules/auth/schemas.py`, `backend/app/modules/submission/router.py`,
  new `backend/app/modules/auth/rate_limit.py`, new `backend/app/modules/submission/validation.py`,
  `backend/tests/test_production_routing.py`, `backend/tests/test_seed_accounts.py`,
  new `backend/tests/test_security_remediation_phase_a.py`,
  `frontend/src/components/ProofPreviewModal.tsx`, new `frontend/src/lib/proofUrl.ts` and
  `proofUrl.test.ts`, `frontend/package.json` / `package-lock.json` (Vitest test runner).
- Blueprint/env example updated (files only, no provider settings touched): `render.yaml` now
  supplies `CORS_ORIGINS` from `RENDER_EXTERNAL_URL`, and `.env.example` documents explicit origins
  and env-only seed passwords. No deployment was triggered.
- Phase B implemented: status constants, timezone helper, new migrations 0017/0018/0019,
  ownership checks, locked review, atomic XP increments, savepoint streak creation, daily routines.
- Commit blocker remains: Git has no configured author identity; no commits were made.
- Phases C–F completed: proof/deep-link/workflow fixes, CI/achievement/ownership/timezone fixes,
  remaining audit items, final regression and report. Final verdict: CONDITIONALLY READY.
- `plan.txt` follow-up: Checkpoint 0 re-checked (blocked on owner env), local health probes
  verified, Phase 5 N+1 group-feed queries fixed with a query-count test, and
  `tasks/PLAN_EXECUTION_REPORT.md` records gate status. Phases 6–8 not started (Checkpoint 5 gate).

# Security Remediation Report — Real-Life Rivals

## Executive summary

All 20 numbered findings have been addressed in code or explicitly documented as an owner-configured
limitation. The four account-takeover paths (token leak, public seed passwords, onboarding password
reset, refresh/logout mismatch) are closed. CORS is restricted, proof URLs are validated on both
sides, and the submission → review → XP path now uses ownership checks, row locks, database-side
increments and unique constraints. Daily routines reset by local day, streaks share one day
definition, and emailed links open the right screens.

The code is **CONDITIONALLY READY**: private photo storage, SMTP, seeded-password rotation, the
production CORS value and isolated-PostgreSQL verification remain owner actions. The app was never
deployed and no production data was touched.

## Findings and final status

| # | Finding | Severity | Final status | Verification |
| --- | --- | --- | --- | --- |
| 1 | Forgot-password token leakage | Critical | Fixed | 7 tests passing |
| 2 | Hardcoded seeded-account passwords | Critical | Fixed in code; rotation pending owner | 4 new + 5 updated tests passing |
| 3 | Insecure onboarding password change | High | Fixed | 3 tests passing |
| 4 | Refresh-token and logout inconsistency | High | Fixed | 4 tests passing |
| 5 | Insecure CORS configuration | High | Fixed in code; deploy value pending owner | 2 new + 2 updated tests passing |
| 6 | Unsafe proof URLs | High | Fixed | 7 tests passing (pytest + Vitest) |
| 7 | Assignment ownership and duplicate submissions | Critical | Fixed | 4 tests passing; migration 0017 |
| 8 | Conflicting concurrent reviews | Critical | Fixed | 1 test passing; migration 0018 |
| 9 | Concurrent XP award races | Critical | Fixed | 2 tests + updated unit test passing |
| 10 | Concurrent streak-row creation | High | Fixed | 1 test passing; migration 0019 |
| 11 | Pending-review status mismatch | High | Fixed | 1 test passing |
| 12 | Daily routines pay XP only once | High | Fixed | 2 tests + updated tests passing |
| 13 | Photo proof upload broken | High | Partially fixed / blocked | 2 tests passing; storage provider required |
| 14 | Email verification/reset deep links | High | Fixed | 3 Vitest tests passing |
| 15 | UI-created challenge proof flow | High | Fixed | 1 test passing |
| 16 | Verification script mutates live DB | Critical | Fixed | 3 tests passing |
| 17 | CI misleading results | High | Fixed | 1 test passing; CI config updated |
| 18 | Achievements never unlock | Medium | Fixed | 5 tests passing |
| 19 | Challenge ownership checks missing | High | Fixed | 2 tests passing |
| 20 | Timezone dependency missing | Medium | Fixed | 2 tests passing |

Additional findings reviewed: `is_active`/`email_verified` now checked on login, refresh and session
validation; password change and reset revoke sessions; the published dev JWT constant was replaced
with a per-process random secret; frontend refresh and logout now work; CSRF posture reviewed
(`SameSite=Lax` cookies, no token in localStorage); Vite proxy, dashboard error handling, Routines
loading, Alembic downgrade data preservation, verify-skip reporting and the Docker port mapping are
fixed. The unused Redis service is left alone by design. N+1 user lookups in the group
pending-review feed, challenge-submissions list, and challenge serialization were fixed in the
`plan.txt` follow-up and are covered by a query-count regression test.

## Root causes

- **Auth/session:** failure branches returned raw tokens; the seeder had source-code passwords;
  onboarding changed passwords without re-authentication; the refresh cookie held a token different
  from the stored hash.
- **Integrity:** unlocked ORM read-modify-write on XP, no unique keys on review/streak/submission,
  a status string mismatch, and a historical boolean used as "completed today".
- **Frontend/ops:** unvalidated proof URLs and deep links ignored by the SPA, a verification script
  pointing at the shared database, CI that skipped SPA tests, and no timezone data on Windows.

## Files changed

Backend: `app/core/config.py`, `app/core/time_utils.py`, `app/db/seed_private_users.py`,
`app/modules/auth/{router.py,schemas.py,rate_limit.py}`, `app/modules/submission/{router.py,status.py,validation.py}`,
`app/modules/game/services/{xp_service.py,streak_service.py,achievement_service.py}`,
`app/modules/routine/{router.py,service.py}`, `app/modules/group/router.py`,
`app/modules/challenge/router.py`, `app/models/{submission.py,verification_review.py,streak.py}`,
`requirements.txt`, `tests/*`, and the three new Alembic revisions 0017–0019.

Frontend: `src/App.tsx`, `src/components/{Dashboard.tsx,ProofPreviewModal.tsx}`, new
`src/lib/{proofUrl.ts,deepLink.ts,apiRetry.ts}` plus their Vitest tests, `vite.config.ts`,
`package.json`, `package-lock.json`.

Config/docs: `.github/workflows/ci.yml`, `.env.example`, `render.yaml`, `docker-compose.yml`,
`backend/alembic/versions/0016_widen_xp_source_id.py`, and the three `tasks/SECURITY_REMEDIATION_*.md`
documents.

## Database migrations created

- `0017_unique_submission_per_assignment.py` — one submission per `(assignment_id, user_id)`.
- `0018_unique_review_per_submission.py` — one final review per submission.
- `0019_unique_streak_per_user_group.py` — one streak row per `(user_id, group_id)`.
- `0016_widen_xp_source_id.py` — downgrade now refuses instead of deleting XP history.

All new constraints first check for existing duplicates and **raise with a report** if found; they
delete nothing. `alembic heads` = 0019 and `alembic upgrade head --sql` succeeds offline. No
migration was applied to Supabase.

## Tests executed

- Backend: `python -m pytest -q` with a local dummy DB URL — **184 passed, 0 failed, 0 skipped**,
  12 subtests passed.
- Frontend: `npm test` — **9 passed** (3 files); `npm run build` — succeeded.
- Alembic: `heads` and offline `upgrade head --sql` — succeeded.
- `git diff --check` — clean; `app.main` imports with a dummy DB URL.

Test counts by phase: A 143 → B 161 → C 164 → D 177 → E 183 → plan follow-up 184. Existing tests that asserted the old
insecure behavior (dev fallback passwords, wildcard CORS, non-atomic XP increment, historical routine
boolean) were rewritten to assert the required behavior; none were skipped or deleted.

## CI status

Workflow updated: backend job sets a safe dummy `DATABASE_URL`, builds the SPA before pytest, validates
migrations with offline SQL, and runs pytest; frontend job runs `npm test` and `npm run build`.
GitHub Actions itself could not be executed locally, so CI status is **verified by configuration and
local equivalents, not by a live GitHub run**.

## Remaining manual actions / required owner configuration

1. Rotate the two seeded account passwords using `python -m app.db.rotate_seeded_passwords` with the
   values set on Render. The old source-code values must be treated as compromised. **Not run here.**
2. Configure a strong unique `JWT_SECRET_KEY` in the deployment environment.
3. Confirm `CORS_ORIGINS` matches the deployed origin (the blueprint now derives it from
   `RENDER_EXTERNAL_URL`); add custom domains explicitly.
4. Configure SMTP to deliver verification and reset emails.
5. Configure private S3-compatible proof storage and integration-test photo upload before enabling it.
   The broken `/upload-url` endpoint is removed; oversized base64 proofs now fail with 413.
6. Provide an isolated PostgreSQL instance to execute the three new migrations and the concurrency
   tests. SQLite cannot prove PostgreSQL `FOR UPDATE`/unique-violation behavior.
7. Run `verify_master_task.py` only with `ALLOW_MUTATING_VERIFY=1` and an isolated `TEST_DATABASE_URL`.
8. Set a git author identity — commits were not made because none is configured.

## Known limitations

- Photo upload is intentionally disabled until storage is configured; acceptance criterion 14 is
  therefore not met in this environment.
- The seeded accounts may already exist in the shared Supabase database with compromised passwords.
  This remediation cannot rotate them without owner approval.
- PostgreSQL locking/uniqueness and a live `alembic upgrade head` were not executed.
- `npm audit` reports 6 advisories confined to the dev-only test toolchain (Vitest 2 / Vite 5:
  `@vitest/mocker`, `tinypool`, `esbuild`). None ship in the production bundle. Clearing them needs
  breaking major upgrades (Vitest 5, Vite 8) outside this remediation milestone — deferral reviewed
  **2026-12-12**, revisit before the next release.

## Deployment readiness verdict

**CONDITIONALLY READY** — code fixes and local verification are complete; owner configuration
(password rotation, JWT secret, CORS/SMTP/storage) and isolated-PostgreSQL verification remain.

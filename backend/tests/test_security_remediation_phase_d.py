"""Regression tests for Phase D (findings 16-20)."""
import importlib
import pathlib
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core import time_utils
from app.modules.game.services import achievement_service

ROOT = pathlib.Path(__file__).resolve().parents[2]


class Finding16VerifySafety(unittest.TestCase):
    def test_verify_script_refuses_without_explicit_gate(self):
        safety = importlib.import_module("tests.verify_safety")
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit):
                safety.ensure_safe_to_mutate()

    def test_verify_script_refuses_a_supabase_url(self):
        safety = importlib.import_module("tests.verify_safety")
        env = {
            "ALLOW_MUTATING_VERIFY": "1",
            "TEST_DATABASE_URL": "postgresql://postgres:x@aws-0-region.pooler.supabase.com:6543/postgres",
        }
        with patch.dict("os.environ", env, clear=True):
            with self.assertRaises(SystemExit):
                safety.ensure_safe_to_mutate()

    def test_isolated_url_is_allowed(self):
        safety = importlib.import_module("tests.verify_safety")
        env = {
            "ALLOW_MUTATING_VERIFY": "1",
            "TEST_DATABASE_URL": "postgresql://u:p@localhost:5432/test_db",
        }
        with patch.dict("os.environ", env, clear=True):
            base = safety.ensure_safe_to_mutate()
        self.assertTrue(base.startswith("http://127.0.0.1:"))


class Finding17Ci(unittest.TestCase):
    def test_ci_runs_backend_frontend_and_migration_checks(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("DATABASE_URL:", ci)
        self.assertIn("npm run build", ci)
        self.assertIn("npm test", ci)
        self.assertIn("alembic upgrade head --sql", ci)
        routing = (ROOT / "backend" / "tests" / "test_production_routing.py").read_text(encoding="utf-8")
        self.assertNotIn("skipUnless", routing)


class Finding18Achievements(unittest.TestCase):
    def ach(self, condition_type, value=1, reward=50):
        achievement = MagicMock()
        achievement.condition_type = condition_type
        achievement.condition_value = value
        achievement.xp_reward = reward
        return achievement

    def user(self, xp=0, streak=0):
        user = MagicMock()
        user.lifetime_xp = xp
        user.current_streak = streak
        return user

    def test_xp_milestone_unlocks_on_any_trigger(self):
        self.assertTrue(achievement_service.should_unlock(
            self.ach("XP_MILESTONE", 1000), self.user(xp=1200), "routine_completed", 0, 0
        ))
        self.assertFalse(achievement_service.should_unlock(
            self.ach("XP_MILESTONE", 1000), self.user(xp=999), "routine_completed", 0, 0
        ))

    def test_streak_and_routine_conditions(self):
        self.assertTrue(achievement_service.should_unlock(
            self.ach("STREAK_X", 3), self.user(streak=3), "submission_approved", 0, 0
        ))
        self.assertTrue(achievement_service.should_unlock(
            self.ach("ROUTINE_MASTER", 50), self.user(), "routine_completed", 0, 50
        ))

    def test_first_submission_requires_an_approved_submission(self):
        self.assertFalse(achievement_service.should_unlock(
            self.ach("FIRST_SUBMISSION"), self.user(), "submission_approved", 0, 0
        ))
        self.assertTrue(achievement_service.should_unlock(
            self.ach("FIRST_SUBMISSION"), self.user(), "submission_approved", 1, 0
        ))

    def test_unlock_is_idempotent_and_reward_paid_once(self):
        user = self.user(xp=1200)
        achievement = self.ach("XP_MILESTONE", 1000, reward=100)
        achievement.id = "ach-id"
        achievement.slug = "xp_1000"
        achievement.title = "Rising Star"

        first_db = MagicMock()
        first_db.get.return_value = user
        first_db.execute.return_value.scalars.side_effect = [
            MagicMock(all=MagicMock(return_value=[achievement])),
            MagicMock(all=MagicMock(return_value=[])),
        ]
        second_db = MagicMock()
        second_db.get.return_value = user
        second_db.execute.return_value.scalars.side_effect = [
            MagicMock(all=MagicMock(return_value=[achievement])),
            MagicMock(all=MagicMock(return_value=[achievement.id])),
        ]
        with patch.object(achievement_service, "award_xp", return_value={"awarded": True}) as award:
            first = achievement_service.check_and_unlock_achievements(first_db, "user-id", "xp_awarded")
            second = achievement_service.check_and_unlock_achievements(second_db, "user-id", "xp_awarded")
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        award.assert_called_once()


class Finding19ChallengeOwnership(unittest.TestCase):
    def test_non_owner_cannot_publish(self):
        router = importlib.import_module("app.modules.challenge.router")
        challenge = MagicMock()
        challenge.creator_id = "owner"
        db = MagicMock()
        db.get.return_value = challenge
        user = MagicMock()
        user.id = "other"
        with self.assertRaises(HTTPException) as caught:
            router.publish_challenge("id", user, db)
        self.assertEqual(caught.exception.status_code, 403)

    def test_non_owner_cannot_assign(self):
        router = importlib.import_module("app.modules.challenge.router")
        challenge = MagicMock()
        challenge.creator_id = "owner"
        db = MagicMock()
        db.get.return_value = challenge
        user = MagicMock()
        user.id = "other"
        with self.assertRaises(HTTPException) as caught:
            router.assign_challenge("id", {"user_ids": ["other"]}, user, db)
        self.assertEqual(caught.exception.status_code, 403)


class Finding20Timezone(unittest.TestCase):
    def test_day_rollover_between_utc_and_kolkata(self):
        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                instant = datetime(2026, 12, 12, 20, 30, tzinfo=timezone.utc)
                return instant if tz is None else instant.astimezone(tz)

        with patch.object(time_utils, "datetime", Frozen):
            self.assertEqual(time_utils.today_in_timezone("UTC"), date(2026, 12, 12))
            self.assertEqual(time_utils.today_in_timezone("Asia/Kolkata"), date(2026, 12, 13))

    def test_invalid_and_missing_timezones_fall_back_to_utc(self):
        self.assertEqual(time_utils.today_in_timezone("Not/AZone"),
                         datetime.now(timezone.utc).date())
        self.assertEqual(time_utils.today_in_timezone(None),
                         datetime.now(timezone.utc).date())


if __name__ == "__main__":
    unittest.main()

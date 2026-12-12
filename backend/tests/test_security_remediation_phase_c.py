"""Regression tests for Phase C (findings 13-15)."""
import importlib
import unittest
import uuid
from unittest.mock import MagicMock

from fastapi import HTTPException

challenge_router = importlib.import_module("app.modules.challenge.router")
submission_router = importlib.import_module("app.modules.submission.router")


def fake_user():
    user = MagicMock()
    user.id = uuid.uuid4()
    return user


class Finding13PhotoUpload(unittest.TestCase):
    def test_broken_upload_url_endpoint_is_removed(self):
        paths = {getattr(route, "path", "") for route in submission_router.router.routes}
        self.assertNotIn("/submissions/upload-url", paths)

    def test_oversized_base64_proof_is_rejected_with_a_clear_error(self):
        user = fake_user()
        assignment = MagicMock()
        assignment.user_id = user.id
        assignment.challenge_id = uuid.uuid4()
        assignment.status = "pending"
        db = MagicMock()
        db.get.return_value = assignment
        payload = {
            "assignment_id": str(uuid.uuid4()),
            "proof_type": "photo",
            "proof_url": "data:image/png;base64," + "A" * 2000,
        }
        with self.assertRaises(HTTPException) as caught:
            submission_router.create_submission(payload, user, db)
        self.assertEqual(caught.exception.status_code, 413)
        db.add.assert_not_called()


class Finding15ChallengeAssignment(unittest.TestCase):
    def test_creating_a_challenge_also_assigns_it_to_the_creator(self):
        user = fake_user()
        db = MagicMock()
        challenge_router.create_challenge(
            {"title": "Run 5 km", "proof_type": "text", "challenge_type": "GROUP_OPEN"},
            user, db,
        )
        created = [call.args[0] for call in db.add.call_args_list]
        self.assertEqual(len(created), 2)
        self.assertIsInstance(created[1], challenge_router.ChallengeAssignment)
        self.assertEqual(created[1].user_id, user.id)
        self.assertEqual(created[1].challenge_id, created[0].id)


if __name__ == "__main__":
    unittest.main()

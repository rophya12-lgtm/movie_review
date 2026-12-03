import unittest
from unittest.mock import Mock, patch

import app as backend


class BackendTests(unittest.TestCase):
    def setUp(self):
        backend.SUPABASE_URL = "https://example.supabase.co"
        backend.SUPABASE_PUBLISHABLE_KEY = "test-publishable-key"
        backend.auth_sessions.clear()
        self.client = backend.app.test_client()

    def tearDown(self):
        backend.auth_sessions.clear()

    @staticmethod
    def response(status_code, payload):
        result = Mock()
        result.status_code = status_code
        result.ok = 200 <= status_code < 300
        result.json.return_value = payload
        return result

    @patch("app.requests.post")
    def test_demo_login_and_review_insert(self, post):
        post.side_effect = [
            self.response(200, {
                "access_token": "user-access-token",
                "user": {"id": "user-id"},
            }),
            self.response(201, {}),
        ]

        with self.client:
            login = self.client.post(
                "/api/login",
                json={"username": "reviewer", "password": "movie123"},
            )
            self.assertEqual(login.status_code, 200)

            review = self.client.post(
                "/api/reviews",
                json={
                    "name": "Aarav",
                    "gender": "Male",
                    "movie": "Interstellar",
                    "rating": 5,
                },
            )

        self.assertEqual(review.status_code, 201)
        insert_call = post.call_args_list[1]
        self.assertEqual(insert_call.args[0], "https://example.supabase.co/rest/v1/reviews")
        self.assertEqual(insert_call.kwargs["headers"]["Authorization"], "Bearer user-access-token")
        self.assertEqual(insert_call.kwargs["json"]["user_id"], "user-id")

    @patch("app.requests.post")
    def test_invalid_demo_login_does_not_contact_supabase(self, post):
        response = self.client.post(
            "/api/login",
            json={"username": "wrong", "password": "wrong"},
        )

        self.assertEqual(response.status_code, 401)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()

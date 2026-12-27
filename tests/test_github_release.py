import unittest
from unittest.mock import patch

from scripts.github_release import GitHub, GitHubError


@patch("scripts.github_release.time.sleep")
class ClientTest(unittest.TestCase):
    def setUp(self):
        with patch.dict("os.environ", GITHUB_REPOSITORY="example/project", GH_TOKEN="fixture"):
            self.api = GitHub()

    def test_assets_past_first_page(self, sleep):
        with patch.object(self.api, "_request", side_effect=[list(range(100)), [100, 101]]) as request:
            self.assertEqual(self.api.assets(12), list(range(102)))
            self.assertEqual(request.call_args_list[-1].args[:2], ("GET", "/12/assets?per_page=100&page=2"))

    def test_transient_and_rate_limit(self, sleep):
        replies = [GitHubError(503, "busy", {}), GitHubError(429, "slow down", {"Retry-After": "31"}), []]
        with patch.object(self.api, "_request", side_effect=replies):
            self.assertEqual(self.api.assets(12), [])
            self.assertGreaterEqual(sleep.call_args.args[0], 31)

    def test_access_error_never_creates_release(self, sleep):
        with patch.object(self.api, "_request", side_effect=GitHubError(403, "Forbidden", {})) as request:
            with self.assertRaises(GitHubError):
                self.api.release("Packages")
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    @patch.dict("os.environ", GITHUB_SHA="a" * 40)
    def test_first_publish_and_lost_create_response(self, sleep):
        replies = [GitHubError(404, "Not Found", {}), ConnectionResetError(), {"id": 3}]
        with patch.object(self.api, "_request", side_effect=replies) as request:
            self.assertEqual(self.api.release("x86-64-disk")["id"], 3)
            self.assertEqual([call.args[0] for call in request.call_args_list], ["GET", "POST", "GET"])
            self.assertEqual(request.call_args_list[1].args[2]["target_commitish"], "a" * 40)

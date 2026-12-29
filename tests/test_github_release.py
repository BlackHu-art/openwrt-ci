import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.github_release import GitHub, GitHubError


SHA = "a" * 40
TAG = "x86-64-6.12.122-20261229-r123-a1-" + SHA[:12]
ARGS = (TAG, "Title", "Body", SHA)
DRAFT = {"id": 7, "draft": True, "tag_name": TAG, "target_commitish": SHA}
PUBLIC = dict(DRAFT, draft=False)
REF = {"ref": "refs/tags/" + TAG, "object": {"type": "commit", "sha": SHA}}
MISSING = GitHubError(404, "Not Found", {})


@patch("scripts.github_release.time.sleep")
class ClientTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", GITHUB_REPOSITORY="example/project", GH_TOKEN="fixture", GITHUB_SHA=SHA)
        env.start()
        self.addCleanup(env.stop)
        self.api = GitHub()
        self.request = self.enterContext(patch.object(self.api, "_request"))

    def create(self, response=DRAFT):
        self.request.side_effect = [MISSING, [], response]
        self.api.create_draft(*ARGS)
        self.request.reset_mock()

    def test_assets_past_first_page(self, sleep):
        self.request.side_effect = [list(range(100)), [100, 101]]
        self.assertEqual(self.api.assets(12), list(range(102)))
        self.assertEqual(self.request.call_args.args[:2], ("GET", "/releases/12/assets?per_page=100&page=2"))

    def test_transient_and_rate_limit(self, sleep):
        self.request.side_effect = [GitHubError(503, "busy", {}), GitHubError(429, "slow", {"Retry-After": "31"}), []]
        self.assertEqual(self.api.assets(12), [])
        self.assertGreaterEqual(sleep.call_args.args[0], 31)

    def test_access_error_never_creates_release(self, sleep):
        self.request.side_effect = GitHubError(403, "Forbidden", {})
        with self.assertRaises(GitHubError):
            self.api.create_draft(*ARGS)
        self.assertEqual(self.request.call_count, 1)
        sleep.assert_not_called()

    def test_reject_wrong_commit(self, sleep):
        for sha in ("master", "a" * 7, "b" * 40):
            with self.assertRaises(ValueError):
                self.api.create_draft(TAG, "Title", "Body", sha)
        self.request.assert_not_called()

    def test_existing_tag_or_release_including_drafts_is_untouched(self, sleep):
        for replies in ([REF], [MISSING, [PUBLIC]], [MISSING, [{"tag_name": TAG}]],
                        [MISSING, [{"tag_name": "other"}] * 100, [DRAFT]]):
            self.request.side_effect = replies
            with self.assertRaises(ValueError):
                self.api.create_draft(*ARGS)
            self.assertTrue(all(c.args[0] == "GET" for c in self.request.call_args_list))
        self.assertEqual(self.request.call_args.args[1], "/releases?per_page=100&page=2")

    def test_lost_create_response_does_not_adopt_or_recreate(self, sleep):
        self.request.side_effect = [MISSING, [], ConnectionResetError(), DRAFT]
        with self.assertRaises(ConnectionResetError):
            self.api.create_draft(*ARGS)
        self.assertEqual([c.args[0] for c in self.request.call_args_list], ["GET", "GET", "POST"])
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        self.assertEqual(self.request.call_count, 3)

    def test_reject_non_draft_or_wrong_creation_response(self, sleep):
        for item in (PUBLIC, dict(DRAFT, tag_name="previous"), dict(DRAFT, target_commitish="b" * 40)):
            with self.assertRaises(ValueError):
                self.create(item)

    def test_create_upload_and_publish_once(self, sleep):
        self.request.side_effect = [MISSING, [], DRAFT]
        self.assertEqual(self.api.create_draft(*ARGS), DRAFT)
        self.assertEqual(self.request.call_args.args, ("POST", "/releases", {
            "tag_name": TAG, "target_commitish": SHA, "draft": True, "make_latest": "false",
            "name": "Title", "body": "Body"}))
        self.request.side_effect = [DRAFT, {"id": 11}]
        path = Path("new image.bin")
        self.assertEqual(self.api.upload(7, path, path.name)["id"], 11)
        self.assertEqual(self.request.call_args.args, ("POST", "/releases/7/assets?name=new+image.bin"))
        self.assertEqual(self.request.call_args.kwargs["file"], path)
        self.request.side_effect = [[DRAFT], DRAFT, REF, PUBLIC, PUBLIC, REF]
        self.assertEqual(self.api.publish_draft(7, *ARGS), PUBLIC)
        self.assertEqual([c.args[1] for c in self.request.call_args_list[-6:]],
                         ["/releases?per_page=100&page=1", "/releases/7", "/git/refs", "/releases/7",
                          "/releases/tags/" + TAG, "/git/ref/tags/" + TAG])
        post, edit = self.request.call_args_list[-4:-2]
        self.assertEqual(post.args, ("POST", "/git/refs", {"ref": "refs/tags/" + TAG, "sha": SHA}))
        self.assertEqual(edit.args, ("PATCH", "/releases/7", {
            "tag_name": TAG, "target_commitish": SHA, "draft": False, "make_latest": "false",
            "name": "Title", "body": "Body"}))
        self.request.reset_mock()
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        with self.assertRaises(ValueError):
            self.api.upload(7, path, path.name)
        self.request.assert_not_called()

    def test_only_upload_to_owned_live_draft(self, sleep):
        self.create()
        with self.assertRaises(ValueError):
            self.api.upload(8, Path("x"), "x")
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, TAG, "Title", "Body", "b" * 40)
        self.request.assert_not_called()
        for obj in (PUBLIC, dict(DRAFT, id=8), dict(DRAFT, tag_name="other"), dict(DRAFT, target_commitish="b" * 40)):
            self.request.side_effect = [obj]
            with self.assertRaises(ValueError):
                self.api.upload(7, Path("x"), "x")
        self.assertTrue(all(c.args[:2] == ("GET", "/releases/7") for c in self.request.call_args_list))

    def test_publish_rechecks_draft_and_ref_collision(self, sleep):
        self.create()
        self.request.side_effect = [[DRAFT, dict(DRAFT, id=8)]]
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        self.request.side_effect = [[DRAFT], PUBLIC]
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        self.request.side_effect = [[DRAFT], DRAFT, GitHubError(422, "Reference already exists", {})]
        with self.assertRaises(GitHubError):
            self.api.publish_draft(7, *ARGS)
        self.assertEqual([c.args[0] for c in self.request.call_args_list if c.args[0] != "GET"], ["POST"])

    def test_invalid_tag_or_changed_public_identity_never_accepted(self, sleep):
        bad = dict(REF, object={"type": "commit", "sha": "b" * 40})
        for replies in ([bad], [REF, dict(PUBLIC, id=8)], [REF, DRAFT],
                        [REF, PUBLIC, dict(PUBLIC, id=8)], [REF, PUBLIC, PUBLIC, bad]):
            self.api = GitHub()
            self.request = self.enterContext(patch.object(self.api, "_request"))
            self.create()
            self.request.side_effect = [[DRAFT], DRAFT, *replies]
            with self.assertRaises(ValueError):
                self.api.publish_draft(7, *ARGS)
            self.assertFalse(any(c.args[0] == "DELETE" for c in self.request.call_args_list))

    def test_lost_publish_response_is_reconciled_read_only(self, sleep):
        self.create()
        self.request.side_effect = [[DRAFT], DRAFT, REF, TimeoutError(), PUBLIC, MISSING, PUBLIC, REF]
        self.assertEqual(self.api.publish_draft(7, *ARGS), PUBLIC)
        self.assertEqual([c.args[0] for c in self.request.call_args_list].count("PATCH"), 1)

    def test_lost_ref_creation_does_not_publish(self, sleep):
        self.create()
        self.request.side_effect = [[DRAFT], DRAFT, TimeoutError()]
        with self.assertRaises(TimeoutError):
            self.api.publish_draft(7, *ARGS)
        self.assertEqual([c.args[0] for c in self.request.call_args_list], ["GET", "GET", "POST"])

    def test_temporary_draft_name_is_not_a_public_tag(self, sleep):
        temporary = dict(DRAFT, tag_name="untagged-aa47b")
        self.create(temporary)
        self.request.side_effect = [[temporary], temporary, REF, dict(temporary, draft=False)]
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        self.assertEqual(self.request.call_args.args[2]["tag_name"], TAG)

    def test_recheck_ref_and_draft_before_retrying_rate_limited_publish(self, sleep):
        self.create()
        slow = GitHubError(429, "slow down", {"Retry-After": "37"})
        self.request.side_effect = [[DRAFT], DRAFT, REF, slow, DRAFT, REF, PUBLIC, PUBLIC, REF]
        self.assertEqual(self.api.publish_draft(7, *ARGS), PUBLIC)
        self.assertEqual([c.args[0] for c in self.request.call_args_list].count("PATCH"), 2)
        self.assertGreaterEqual(sleep.call_args.args[0], 37)

    def test_never_retry_publish_on_changed_ref(self, sleep):
        self.create()
        bad = dict(REF, object={"type": "commit", "sha": "b" * 40})
        self.request.side_effect = [[DRAFT], DRAFT, REF, TimeoutError(), DRAFT, bad]
        with self.assertRaises(ValueError):
            self.api.publish_draft(7, *ARGS)
        self.assertEqual([c.args[0] for c in self.request.call_args_list].count("PATCH"), 1)

    def test_lost_last_publish_response_can_be_verified(self, sleep):
        self.create()
        replies = [TimeoutError(), DRAFT, REF] * 4
        self.request.side_effect = [[DRAFT], DRAFT, REF, *replies, TimeoutError(), PUBLIC, PUBLIC, REF]
        self.assertEqual(self.api.publish_draft(7, *ARGS), PUBLIC)
        self.assertEqual([c.args[0] for c in self.request.call_args_list].count("PATCH"), 5)


class TransportTest(unittest.TestCase):
    @patch.dict("os.environ", GITHUB_REPOSITORY="example/project", GH_TOKEN="fixture", GITHUB_SHA=SHA)
    @patch("scripts.github_release.time.sleep")
    @patch("scripts.github_release.http.client.HTTPSConnection")
    def test_endpoints_and_upload_stream(self, connect, sleep):
        api = GitHub()
        conn = connect.return_value
        replies = [(404, {}), (200, []), (201, DRAFT), (200, DRAFT), (201, {"id": 27})]
        conn.getresponse.side_effect = [Mock(status=s, headers={}, read=Mock(return_value=json.dumps(d).encode()))
                                        for s, d in replies]
        api.create_draft(*ARGS)
        path = Path(__file__)
        api.upload(7, path, "check.bin")
        self.assertEqual(connect.call_args.args[0], "uploads.github.com")
        self.assertEqual([c.args[1] for c in conn.request.call_args_list], [
            "/repos/example/project/git/ref/tags/" + TAG, "/repos/example/project/releases?per_page=100&page=1",
            "/repos/example/project/releases", "/repos/example/project/releases/7",
            "/repos/example/project/releases/7/assets?name=check.bin",
        ])
        _, _, stream, headers = conn.request.call_args.args
        self.assertTrue(stream.closed)
        self.assertEqual(headers["Content-Length"], str(path.stat().st_size))

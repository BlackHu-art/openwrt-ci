import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.publish_release import publish, verify_plugins
from scripts.release_tags import firmware_tag


class DraftAPI:
    def __init__(self):
        self.files = {}
        self.public = False
        self.created = False
        self.failure = None
        self.calls = 0

    def create_draft(self, tag, title, body, sha):
        self.created = True
        self.identity = tag, title, body, sha
        return {"id": 7}

    def assets(self, rid):
        assert rid == 7
        rows = list(self.files.values())
        if len(rows) == 2 and self.failure == "extra":
            rows.append(dict(rows[0], name="another.bin"))
        if len(rows) == 2 and self.failure == "changed":
            rows[0] = dict(rows[0], id=99)
        return rows

    def upload(self, rid, path, name):
        assert self.created and not self.public and rid == 7
        assert name == path.name and name not in self.files
        self.calls += 1
        if self.failure == "timeout" and self.calls == 1:
            raise TimeoutError()
        item = {"name": name, "id": self.calls, "state": "uploaded", "size": path.stat().st_size,
                "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
        self.files[name] = item
        if self.failure == "digest":
            item["digest"] = "sha256:" + "a"*64
        if self.failure == "starter":
            item["state"] = "starter"
            raise TimeoutError()
        if self.failure == "lost":
            raise TimeoutError()
        return item

    def publish_draft(self, rid, tag, title, body, sha):
        assert rid == 7 and (tag, title, body, sha) == self.identity
        assert len(self.files) == 2 and "<!-- inventory-sha256:" in body
        if self.failure == "publish":
            raise TimeoutError()
        self.public = True
        return {"body": body, "html_url": f"https://github.com/org/test/releases/tag/{tag}"}


@patch.dict("os.environ", GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1", GITHUB_SHA="c"*40)
class PublicationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = DraftAPI()
        self.file = self.root / "image.bin"
        self.file.write_bytes(b"image")
        (self.root / "index.json").write_text("{}")
        self.entries = {"image.bin": {"size": 5, "sha256": hashlib.sha256(b"image").hexdigest()}}

    def run_publish(self, tag=None):
        tag = tag or firmware_tag("IPQ60XX", "IPQ60XX", "6.12.122")
        publish(self.api, self.root, tag, ("title", "content"), self.entries)

    def test_only_publish_fully_checked_files(self):
        self.run_publish()
        self.assertTrue(self.api.public)
        self.assertEqual(self.api.identity[-1], "c"*40)
        self.assertEqual(set(self.api.files), {"image.bin", "index.json"})

    def test_invalid_asset_or_fixed_tag_rejected_before_network(self):
        with self.assertRaises(ValueError):
            self.run_publish("IPQ60XX")
        (self.root / "IMAGE.bin").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.run_publish()
        self.assertFalse(self.api.created)

    def test_require_actual_reviewed_plugin_revision(self):
        for bad in ([], [("https://github.com/laipeng668/luci", "master", "0"*40)]):
            with self.assertRaises(ValueError):
                verify_plugins(bad)

    @patch("scripts.publish_release.time.sleep")
    def test_ambiguous_upload_and_slow_network(self, sleep):
        for failure, calls in [("timeout", 3), ("lost", 2)]:
            with self.subTest(failure=failure):
                self.api = DraftAPI()
                self.api.failure = failure
                self.run_publish()
                self.assertTrue(self.api.public)
                self.assertEqual(self.api.calls, calls)

    @patch("scripts.publish_release.time.sleep")
    def test_failed_attempt_leaves_draft_and_never_exposes_partial_batch(self, sleep):
        for failure in ("starter", "digest", "changed", "extra", "publish"):
            with self.subTest(failure=failure):
                self.api = DraftAPI()
                self.api.failure = failure
                with self.assertRaises((ValueError, TimeoutError)):
                    self.run_publish()
                self.assertTrue(self.api.created)
                self.assertFalse(self.api.public)

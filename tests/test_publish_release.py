"""Exercise replacement and recovery with no network or production credentials."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.publish_release import publish
from scripts.sdk_packages import digest


class Remote:
    def __init__(self):
        self.files = {}
        self.log = []
        self.title, self.body = "old title", "old body"
        self.next_id = 1
        self.fail, self.broken = None, False

    def add(self, name, data):
        entry = {"id": self.next_id, "name": name, "digest": "sha256:" + digest(data),
                 "size": len(data), "state": "uploaded"}
        self.next_id += 1
        self.files[entry["id"]] = entry
        return entry.copy()

    def release(self, tag):
        return {"id": 99, "body": self.body, "name": self.title}

    def assets(self, release):
        return [item.copy() for item in self.files.values()]

    def upload(self, release, path, name):
        self.log.append(("upload", name))
        result = self.add(name, b"bad" if self.broken else path.read_bytes())
        if self.fail == "lost":
            self.fail = None
            raise ConnectionResetError("upload response lost")
        if self.fail == "starter":
            self.fail = None
            self.files[result["id"]]["state"] = "starter"
            raise TimeoutError("incomplete")
        return result

    def rename(self, key, name):
        self.log.append(("rename", name))
        if any(f["name"].casefold() == name.casefold() and f["id"] != key for f in self.files.values()):
            raise ValueError(f"conflict: {name}")
        self.files[key]["name"] = name
        if name == self.fail:
            self.fail = None
            raise RuntimeError("rename response lost")
        return self.files[key].copy()

    def edit(self, release, title, body):
        self.log.append(("edit", body))
        if self.fail == "body" and body == "new body":
            raise RuntimeError("final body failed")
        self.title, self.body = title, body
        return self.release("test")

    def delete(self, key):
        self.log.append(("delete", self.files[key]["name"]))
        del self.files[key]


@patch.dict("os.environ", GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="2")
@patch("scripts.publish_release.time.sleep", lambda _: None)
class PublicationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Remote()
        self.api.add("old-only.bin", b"historical")
        self.api.add("Router.bin", b"old")
        self.api.add("unchanged.bin", b"keep")
        self.api.add("A.sha256sums", b"old sums")
        for filename in ["router.bin", "new.bin", "A.sha256sums", "A.index.json"]:
            (self.root / filename).write_bytes(b"new data")
        (self.root / "unchanged.bin").write_bytes(b"keep")
        self.original = self.api.assets(99)

    def publish(self):
        publish(self.api, "test", self.root, lambda body: ("new title", "new body"))

    def test_all_staged_before_replacement_and_metadata_last(self):
        self.publish()
        actions = self.api.log
        staged = [i for i, (op, name) in enumerate(actions) if op == "upload"]
        renames = [i for i, (op, name) in enumerate(actions) if op == "rename"]
        self.assertLess(max(staged), min(renames))
        self.assertEqual(len(staged), 4)
        self.assertEqual(actions[max(renames)][1], "A.sha256sums")
        self.assertLess(actions.index(("edit", "new body")), next(i for i, a in enumerate(actions) if a[0] == "delete"))
        self.assertIn("更新", actions[0][1])
        self.assertEqual(self.api.files[1], self.original[0])
        self.assertEqual(self.api.files[3], self.original[2])
        self.assertEqual({f["name"] for f in self.api.files.values()},
                         {"old-only.bin"} | {p.name for p in self.root.iterdir()})
        self.assertEqual(self.api.title, "new title")
        before = len(self.api.log)
        self.publish()
        self.assertEqual(len(self.api.log), before)

    def test_recover_after_lost_upload_and_incomplete_upload(self):
        for failure in ("lost", "starter"):
            with self.subTest(failure=failure):
                self.api.fail = failure
                (self.root / "new.bin").write_text(failure)
                self.publish()
                self.assertEqual({f["name"] for f in self.api.files.values()},
                                 {"old-only.bin"} | {p.name for p in self.root.iterdir()})
                self.assertIsNone(self.api.fail)

    def test_wrong_remote_digest_never_replaces_stable_asset(self):
        self.api.broken = True
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(any(op == "rename" for op, _ in self.api.log))
        self.assertEqual(self.api.assets(99), self.original)
        self.assertEqual(self.api.body, "old body")

    def test_rollback_lost_rename_or_final_notes(self):
        for failure in ("router.bin", "A.sha256sums", "body"):
            with self.subTest(failure=failure):
                self.api.fail = failure
                with self.assertRaises(RuntimeError):
                    self.publish()
                self.assertEqual(self.api.assets(99), self.original)
                self.assertEqual(self.api.body, "old body")
                self.assertEqual(self.api.title, "old title")

    def test_invalid_asset_rejected_before_network_writes(self):
        (self.root / "unexpected.txt").touch()
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(self.api.log)

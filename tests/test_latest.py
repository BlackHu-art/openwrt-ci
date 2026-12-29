"""Offline coverage of the public release listing command."""

import contextlib
import gzip
import io
import json
import unittest
from unittest.mock import patch

from scripts import latest
from scripts.build_matrix import expected_archives
from scripts.release_tags import GROUPS, SDK_FULL, inventory_digest

SHA = "123456abcdef" * 3 + "0123"
REPO = "example/test-ci"
RELEASES = f"https://github.com/{REPO}/releases/tag/"


def page(items, compressed=False):
    raw = json.dumps(items).encode()
    response = io.BytesIO(gzip.compress(raw) if compressed else raw)
    response.headers = {"Content-Encoding": "gzip"} if compressed else {}
    return response


def seal(obj):
    inventory = {a["name"]: {"size": a["size"], "sha256": a["digest"].split(":")[1]}
                 for a in obj["assets"]}
    obj["body"] = "Build\n\n<!-- inventory-sha256:" + inventory_digest(inventory) + " -->"
    return obj


def release(group="JDCloud-6.18", run=10, attempt=1, day="20261229"):
    if group == "Packages":
        stem = SDK_FULL
        names = sorted(expected_archives("ALL", "ALL", "ALL")) + ["Packages.index.json"]
    else:
        prefix, series = GROUPS[group]
        stem = f"fw-{group}-k{series}.120"
        names = [prefix + "." + suffix for suffix in (
            "index.json", "sha256sums", "config", "manifest", "Packages.tar.gz",
            "third-party-sources.txt", "config.buildinfo")]
        names.append("firmware-combined.img.gz" if group.startswith("x86") else "sample-sysupgrade.bin")
        if group == "x86-64":
            names.append("firmware-image.iso")
    assets = [{"name": name, "size": 37, "digest": "sha256:" + "c" * 64, "state": "uploaded"} for name in names]
    return seal({"id": run * 100 + attempt, "tag_name": f"{stem}-{day}-r{run}-a{attempt}-{SHA[:12]}",
                 "draft": False, "prerelease": False, "published_at": "2026-12-29T10:31:00Z",
                 "target_commitish": SHA, "assets": assets})


@patch.dict("os.environ", GITHUB_REPOSITORY=REPO, GITHUB_SERVER_URL="https://github.com")
class LatestTest(unittest.TestCase):
    def test_selects_all_firmware_variants_and_full_sdk_independently(self):
        all_groups = [*GROUPS, "Packages"]
        records = [release(name) for name in all_groups]
        self.assertEqual(len(records), 9)
        with patch.object(latest, "pages", return_value=records):
            self.assertEqual(latest.find(all_groups), {
                group: RELEASES + row["tag_name"] for group, row in zip(all_groups, records)})

    def test_order_by_run_and_attempt_not_date_or_input_order(self):
        winner = release(run=10, attempt=10, day="20260201")
        older = [release(run=9, attempt=100), release(run=10, attempt=9)]
        for records in ([*older, winner], [winner, *older]):
            with patch.object(latest, "pages", return_value=records):
                self.assertEqual(latest.find(["JDCloud-6.18"]), {"JDCloud-6.18": RELEASES + winner["tag_name"]})

    def test_invalid_tags_and_commit_provenance(self):
        obj = release()
        tag = obj["tag_name"]
        invalid = ["JDCloud", tag + "-stale", "prefix-" + tag, tag.replace("-k6.18.", "-k6.12."),
                   tag.replace("6.18.120-", "6.18-"), tag.replace("20261229", "20260231"),
                   tag.replace("-r10-", "-r0-"), tag.replace("-a1-", "-a0-"), tag[:-1], tag[:-1] + "9"]
        records = [dict(obj, tag_name=name) for name in invalid]
        records += [dict(obj, target_commitish=s) for s in ("master", SHA[:12], SHA[:-1] + "Z", "a" * 40)]
        records += [dict(obj, draft=True), dict(obj, prerelease=True), dict(obj, published_at=None)]
        with patch.object(latest, "pages", return_value=records):
            self.assertFalse(latest.find(["JDCloud-6.18"]))

    def test_ignore_partial_and_invalid_sdk_publications(self):
        valid = release("Packages", run=4)
        part = release("Packages", run=20)
        part["tag_name"] = part["tag_name"].replace(SDK_FULL, "sdk-part-ALL-ALL-nginx")
        broken = release("Packages", run=30)
        broken["assets"].pop(3)
        with patch.object(latest, "pages", return_value=[part, seal(broken), valid]):
            self.assertEqual(latest.find(["Packages"]), {"Packages": RELEASES + valid["tag_name"]})

    def test_ignore_missing_modified_or_ambiguous_assets(self):
        broken = []
        for changes in ({"state": "starter"}, {"size": 0}, {"digest": None}, {"size": 5},
                        {"name": "another.bin"}, {"digest": "sha256:" + "d" * 64}):
            obj = release()
            obj["assets"][-1].update(changes)
            broken.append(obj)
        duplicate = release()
        duplicate["assets"].append(duplicate["assets"][0])
        broken.append(duplicate)
        removed = release()
        removed["assets"].pop(-1)
        broken.append(removed)
        unmarked = release()
        unmarked["body"] = ""
        broken.append(unmarked)
        missing_index = release()
        missing_index["assets"].pop(0)
        broken.append(seal(missing_index))
        with patch.object(latest, "pages", return_value=broken):
            self.assertFalse(latest.find(["JDCloud-6.18"]))

    def test_fetch_releases_and_asset_pages(self):
        obj = release()
        extra = [dict(obj["assets"][0], name=f"extra-{i}.bin") for i in range(101)]
        obj["assets"].extend(extra)
        seal(obj)
        complete = obj["assets"]
        truncated = dict(obj, assets=complete[:100])
        pages = [[{"draft": True}] * 100, [truncated], complete[:100], complete[100:]]
        with patch.object(latest, "urlopen", side_effect=[page(p, compressed=True) for p in pages]) as get:
            self.assertEqual(latest.find(["JDCloud-6.18"]), {"JDCloud-6.18": RELEASES + obj["tag_name"]})
        api = f"https://api.github.com/repos/{REPO}/releases"
        self.assertEqual([req.args[0].full_url for req in get.call_args_list],
                         [f"{base}?per_page=100&page={page}"
                          for base in (api, api + f"/{obj['id']}/assets") for page in (1, 2)])

    def test_cli_shows_missing_groups_but_single_lookup_fails(self):
        obj = release()
        out, err = io.StringIO(), io.StringIO()
        with patch.object(latest, "pages", return_value=[obj]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(latest.main([]), 0)
            self.assertIn(RELEASES + obj["tag_name"], out.getvalue())
            self.assertIn("JDCloud-NoWiFi-6.12", out.getvalue())
            self.assertEqual(len(out.getvalue().splitlines()), 9)
            out.seek(0)
            out.truncate()
            self.assertNotEqual(latest.main(["Packages"]), 0)
            self.assertTrue(err.getvalue())
            self.assertFalse(out.getvalue())
            self.assertEqual(latest.main(["JDCloud-6.18"]), 0)
            self.assertEqual(out.getvalue().strip(), RELEASES + obj["tag_name"])

    def test_network_failure_never_returns_stale_result(self):
        first = [release()] * 100
        out, err = io.StringIO(), io.StringIO()
        with patch.object(latest, "urlopen", side_effect=[page(first), TimeoutError()]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertNotEqual(latest.main([]), 0)
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())

    @patch("scripts.latest.sys.platform", "darwin")
    @patch("scripts.latest.Path.is_file", return_value=True)
    @patch("scripts.latest.ssl.create_default_context")
    def test_macos_python_uses_system_bundle_only_without_an_existing_store(self, context, exists):
        tls = context.return_value
        for env, certs, fallback in (({}, 0, True), ({}, 2, False), ({"SSL_CERT_FILE": "/custom"}, 0, False)):
            tls.reset_mock()
            tls.cert_store_stats.return_value = {"x509_ca": certs}
            with patch.dict("os.environ", env, clear=True), patch.object(latest, "urlopen", return_value=page([])) as get:
                self.assertEqual(list(latest.pages("")), [])
                self.assertIs(get.call_args.kwargs["context"], tls)
            if fallback:
                tls.load_verify_locations.assert_called_once_with(cafile="/etc/ssl/cert.pem")
            else:
                tls.load_verify_locations.assert_not_called()

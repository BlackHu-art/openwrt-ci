import re
import unittest
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from scripts.customize import default_ip


class DocumentationTest(unittest.TestCase):
    docs = (Path("README.md"), Path("docs/README.md"), Path("AGENTS.md"))

    def test_default_address_and_local_links(self):
        self.assertIn(f"`{default_ip()}`", Path("README.md").read_text())
        for doc in self.docs:
            for url in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                target = urlsplit(url)
                if target.scheme:
                    continue
                path = doc.parent / unquote(target.path) if target.path else doc
                self.assertTrue(path.exists(), f"Missing link {doc} → {url}")
                if target.fragment:
                    self.assertIn("# " + unquote(target.fragment), path.read_text())

    def test_downloads_use_separate_release_searches(self):
        searches = set()
        for doc in self.docs:
            for url in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                target = urlsplit(url)
                if not target.path.startswith("/BlackHu-art/openwrt-ci/releases"):
                    continue
                self.assertEqual(target.path, "/BlackHu-art/openwrt-ci/releases", url)
                if doc == self.docs[0]:
                    self.assertEqual(target.netloc, "github.com")
                    searches.update(parse_qs(target.query).get("q", []))
        groups = ("IPQ60XX", "IPQ807X", "JDCloud-6.18", "JDCloud-NoWiFi-6.18",
                  "JDCloud-6.12", "JDCloud-NoWiFi-6.12", "x86-64", "x86-64-disk")
        for group in groups:
            self.assertIn(f"fw-{group}-k", searches)
        self.assertIn("sdk-full-", searches)
        self.assertIn("sdk-part-", searches)

    def test_latest_and_release_policy(self):
        for doc in self.docs:
            body = doc.read_text()
            self.assertIn("python3 -m scripts.latest Packages", body)
            self.assertIn("ALL / ALL / ALL", body)
        for doc in self.docs[1:]:
            body = doc.read_text()
            for keyword in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "草稿", "历史"):
                self.assertIn(keyword, body)

    def test_history_index(self):
        docs = Path("docs/README.md").read_text()
        for path in Path("docs/superpowers").rglob("*.md"):
            self.assertIn(f"({path.relative_to('docs')})", docs)

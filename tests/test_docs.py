import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from scripts.customize import default_ip


class DocumentationTest(unittest.TestCase):
    def test_default_address_and_local_links(self):
        self.assertIn(f"`{default_ip()}`", Path("README.md").read_text())
        for doc in (Path("README.md"), Path("docs/README.md")):
            for url in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                target = urlsplit(url)
                if target.scheme:
                    continue
                path = doc.parent / unquote(target.path) if target.path else doc
                self.assertTrue(path.exists(), f"Missing link {doc} → {url}")
                if target.fragment:
                    self.assertIn("# " + unquote(target.fragment), path.read_text())

    def test_history_index(self):
        docs = Path("docs/README.md").read_text()
        for path in Path("docs/superpowers").rglob("*.md"):
            self.assertIn(f"({path.relative_to('docs')})", docs)

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.customize import GENERATOR, SYSTEM, apply, default_ip


class CustomizationTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.generator = self.root / GENERATOR
        self.generator.parent.mkdir(parents=True)
        self.generator.write_text("hostname='OpenWrt'\nfoo=192.168.1.10\nlan) ipad=${ipaddr:-\"192.168.1.1\"} ;;\n")
        self.system = self.root / SYSTEM
        self.system.parent.mkdir(parents=True)

    def test_optional_luci(self):
        address = default_ip()
        apply(self.root)
        expected = "hostname='Roc'\nfoo=192.168.1.10\nlan) ipad=${ipaddr:-\"%s\"} ;;\n"
        self.assertEqual(self.generator.read_text(), expected % address)
        self.system.write_text("changed upstream layout\n")
        apply(self.root)
        self.assertEqual(self.system.read_text(), "changed upstream layout\n")

    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "example/fork"})
    def test_fork_link(self):
        self.system.write_text("_('Firmware Version'), (L.isObject(boardinfo.release) ? "
                               "boardinfo.release.description + ' / ' : '') + (luciversion || ''),\n")
        apply(self.root)
        self.assertIn("https://github.com/example/fork/releases", self.system.read_text())
        self.assertIn("Built by Roc", self.system.read_text())

    def test_address_change_is_mandatory(self):
        self.generator.write_text("lan) ipad=${ipaddr:-\"192.168.1.10\"} ;;\n# lan) ipad=${ipaddr:-\"192.168.1.1\"} ;;\n")
        with self.assertRaisesRegex(ValueError, "LAN"):
            apply(self.root)

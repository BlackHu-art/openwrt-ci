import re
import unittest
from pathlib import Path

ROOT = Path(".github/workflows")


class WorkflowTest(unittest.TestCase):
    def test_snapshot_download_budget_only_applies_to_main(self):
        workflow = (ROOT / "Build-Packages.yml").read_text()
        self.assertIn("SDK_DOWNLOAD_TIMEOUT: ${{ matrix.sdk_version == 'main' && '5400' || '3600' }}", workflow)
        self.assertIn("SDK_SHA256: ${{ steps.sdk.outputs.sha256 }}", workflow)
        self.assertIn("SDK_URL: ${{ steps.sdk.outputs.url }}", workflow)

    def test_firmware_entrypoints(self):
        wrappers = [p for p in ROOT.glob("*-*.yml") if p.name.endswith(("-ImmortalWrt.yml", "-LibWrt.yml"))]
        self.assertEqual(len(wrappers), 7)
        scheduled = (ROOT / "Trigger-All-Workflows.yml").read_text()
        for path in wrappers:
            config = path.read_text()
            self.assertTrue(Path(re.search(r"config_file: (.+)", config)[1]).is_file())
            self.assertNotIn("release_summary", config)
            self.assertNotIn("delete_old_workflows", config)
            self.assertIn(f"uses: ./.github/workflows/{path.name}", scheduled)
        self.assertEqual(scheduled.count("github.event_name == 'schedule' ||"), 6)
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.x86_disk_only", scheduled)
        wrapper = (ROOT / "x86-64-ImmortalWrt.yml").read_text()
        self.assertIn("inputs.disk_only && 'x86-64-disk' || 'x86-64'", wrapper)
        self.assertEqual(wrapper.count("default: false"), 2)

    def test_production_safeguards(self):
        firmware = (ROOT / "Build-OpenWrt.yml").read_text()
        self.assertNotIn("gh run delete", firmware)
        self.assertNotIn("touch {}", firmware)
        self.assertEqual(firmware.count("restore-keys:"), 1)
        self.assertLess(firmware.index('make -C "$OPENWRT_PATH" defconfig'), firmware.index("uses: actions/cache@"))
        for name in ("Build-OpenWrt", "Build-Packages"):
            workflow = (ROOT / f"{name}.yml").read_text()
            self.assertIn("python3 -m scripts.publish_release", workflow)
            self.assertNotIn("replacesArtifacts", workflow)
            self.assertNotRegex(workflow, r"(?m)^  (push|pull_request):")

    def test_checks_cannot_publish(self):
        checks = (ROOT / "Checks.yml").read_text()
        for trigger in ("push:", "pull_request:"):
            self.assertIn(trigger, checks)
        self.assertIn("contents: read", checks)
        self.assertNotIn(": write", checks)
        self.assertNotIn("publish_release", checks)
        for path in ROOT.glob("*.yml"):
            for action in re.findall(r"uses: (\S+)", path.read_text()):
                if not action.startswith("./"):
                    self.assertRegex(action, r"^[\w/-]+@[0-9a-f]{40}$")

    def test_release_jobs_require_complete_builds_and_preserve_artifacts(self):
        from scripts.release_tags import GROUPS
        groups = set()
        for path in ROOT.glob("*-ImmortalWrt.yml"):
            if path.name.startswith("JDCloud"):
                group = re.search(r"firmware_group: (\S+)", path.read_text())[1]
                prefix, series = GROUPS[group]
                self.assertIn(f"kernel_file: kernel-{series}", path.read_text())
                self.assertIn(f"artifact_prefix: {prefix}", path.read_text())
                groups.add(group)
        self.assertEqual(len(groups), 4)
        for name in ("Build-Packages", "Build-OpenWrt"):
            text = (ROOT / f"{name}.yml").read_text()
            job = text.split("\n  Release:\n")[1].split("\n  Cleanup:\n")[0]
            self.assertIn("needs: Build", job)
            self.assertIn("digest-mismatch: error", job)
            self.assertNotIn("always()", job)
            self.assertNotIn("overwrite: true", text)
            self.assertNotIn("firmware_tag:", text)
            self.assertNotIn("merge-multiple: true", text)

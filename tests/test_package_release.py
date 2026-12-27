import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.package_release import verify_archive
from scripts.sdk_packages import digest, plan, write_archive


@patch.dict("os.environ", GITHUB_RUN_ID="42", GITHUB_SHA="a" * 40)
class PackageReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "x86_64" / "base"
        self.out.mkdir(parents=True)
        self.path = self.archive("luci-app-frpc", ["frpc", "luci-app-frpc"])

    def archive(self, group, pkgs):
        groups, targets = plan(group, "x86-64", "ALL", set(pkgs), set(pkgs))
        results = [{"target": t, "status": "success", "exit_code": 0} for t in targets]
        info = {"schema_version": 2, "sdk": {"version": "main", "target": "x86", "subtarget": "64", "profile": ""},
                "github": {"run_id": "42", "run_attempt": "1"}, "repository": {"commit": "a" * 40},
                "build": {"package_arch_name": "x86-64", "compile_results": results}}
        members = []
        for pkg in pkgs:
            file = self.out / f"{pkg}-1.0-r1.apk"
            file.write_bytes(b"pkg")
            members.append((pkg, file))
        name = write_archive(self.root, info, group, groups[group], members)
        return self.root / name

    def change_archive(self, edit, rehash=True):
        with ZipFile(self.path) as z:
            data = {name: z.read(name) for name in z.namelist() if name != "SHA256SUMS"}
            checksums = z.read("SHA256SUMS")
        info = json.loads(data["BUILDINFO.json"])
        edit(data, info)
        data["BUILDINFO.json"] = json.dumps(info).encode()
        if rehash:
            checksums = "".join(f"{digest(body)}  {name}\n" for name, body in sorted(data.items())).encode()
        with ZipFile(self.path, "w") as z:
            for name, body in data.items():
                z.writestr(name, body)
            z.writestr("SHA256SUMS", checksums)

    def test_complete_and_shared_variants(self):
        info = verify_archive(self.path)
        self.assertEqual(info["group"]["architectures"], ["x86_64"])
        path = self.archive("nginx", ["nginx-full", "nginx-ssl"])
        self.assertEqual(verify_archive(path)["group"]["required"], ["nginx-full", "nginx-ssl"])
        with patch.dict("os.environ", GITHUB_RUN_ATTEMPT="2"):
            verify_archive(self.path)  # Retrying only Release may reuse the original build.
        with patch.dict("os.environ", GITHUB_RUN_ID="99"), self.assertRaises(ValueError):
            verify_archive(self.path)
        with patch.dict("os.environ", GITHUB_SHA="b" * 40), self.assertRaises(ValueError):
            verify_archive(self.path)

    def test_reject_changed_content(self):
        self.change_archive(lambda data, info: data.update({"main-frpc-1.0-r1-x86-64.apk": b"bad"}), False)
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_archive(self.path)

    def test_reject_incomplete_even_when_hashes_match(self):
        def drop_program(data, info):
            del data[info["group"]["files"].pop(0)["filename"]]
            info["group"]["required"].pop(0)
        self.change_archive(drop_program)
        with self.assertRaises(ValueError):
            verify_archive(self.path)

    def test_reject_failed_target(self):
        self.change_archive(lambda data, info: info["build"]["compile_results"][0].update(exit_code=1))
        with self.assertRaises(ValueError):
            verify_archive(self.path)

    def test_reject_wrong_arch_and_unlisted_extras(self):
        self.change_archive(lambda data, info: info["group"]["files"][0].update(architecture="aarch64"))
        with self.assertRaises(ValueError):
            verify_archive(self.path)
        self.path = self.archive("nginx", ["nginx-full"])
        self.change_archive(lambda data, info: data.update({"other.ipk": b"unknown"}))
        with self.assertRaises(ValueError):
            verify_archive(self.path)

    @patch.dict("os.environ", SELECTED_PACKAGE="ALL", SELECTED_SDK_VERSION="main", SELECTED_ARCH="ALL")
    def test_publish_only_intact_groups_and_report_missing(self):
        from unittest.mock import Mock

        from scripts.publish_release import publish_packages
        valid = self.archive("nginx", ["nginx-full", "nginx-ssl"])
        self.path.write_bytes(b"broken ZIP")
        mock = Mock()
        with patch("scripts.publish_release.publish", mock), self.assertRaises(SystemExit):
            publish_packages(None, self.root)
        mock.assert_called_once()
        index = json.loads((self.root / "Packages.index.json").read_text())
        self.assertEqual(list(index["files"]), [valid.name])
        self.assertEqual(index["files"][valid.name]["sha256"], digest(valid.read_bytes()))
        self.assertIn(self.path.name, index["missing"])

    def test_reject_different_sdk(self):
        self.change_archive(lambda data, info: info["sdk"].update(target="qualcommax"))
        with self.assertRaises(ValueError):
            verify_archive(self.path)

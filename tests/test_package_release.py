import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.package_release import verify_archive
from scripts.sdk_packages import digest, plan, write_archive
from scripts.sources import revision

SOURCE = {"name": "packages-master", "repository": "https://github.com/laipeng668/packages", "ref": "master"}
SOURCE["commit"] = revision("plugins", SOURCE["repository"], SOURCE["ref"])


@patch.dict("os.environ", GITHUB_RUN_ID="42", GITHUB_SHA="a" * 40, GITHUB_RUN_ATTEMPT="1",
            GITHUB_REPOSITORY="test/project")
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
        info = {"schema_version": 2, "sdk": {"version": "main", "target": "x86", "subtarget": "64", "profile": "",
                                           "sha256": "b"*64},
                "github": {"run_id": "42", "run_attempt": "1"},
                "repository": {"commit": "a" * 40, "url": "https://github.com/test/project"},
                "build": {"package_arch_name": "x86-64", "compile_results": results,
                          "package_selection": group, "package_selected_arch": "x86-64"}}
        members = []
        info["sources"] = [SOURCE]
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
    def test_incomplete_batch_makes_no_release(self):
        from scripts.publish_release import publish_packages
        batch = self.root / "downloads"
        row = batch / "main-Packages-x86-64-a1"
        row.mkdir(parents=True)
        self.path.rename(row / self.path.name)
        with patch("scripts.publish_release.publish") as mock:
            with self.assertRaisesRegex(ValueError, "Missing SDK artifacts"):
                publish_packages(None, batch)
            mock.assert_not_called()
        self.assertFalse((batch / "verified").exists())

    @patch.dict("os.environ", SELECTED_PACKAGE="nginx", SELECTED_SDK_VERSION="main", SELECTED_ARCH="x86-64",
                GITHUB_RUN_ATTEMPT="2")
    def test_release_retry_uses_one_complete_row_and_preserves_build_attempt(self):
        from scripts.publish_release import publish_packages
        batch = self.root / "downloads"
        row = batch / "main-Packages-x86-64-a1"
        row.mkdir(parents=True)
        valid = self.archive("nginx", ["nginx-full", "nginx-ssl"])
        valid.rename(row / valid.name)
        newer = batch / "main-Packages-x86-64-a2"
        newer.mkdir()
        with patch("scripts.publish_release.publish") as mock:
            with self.assertRaisesRegex(ValueError, "Incomplete SDK batch"):
                publish_packages(None, batch)
            mock.assert_not_called()
            newer.rmdir()
            publish_packages(None, batch)
            mock.assert_called_once()
        index = json.loads((batch / "verified/Packages.index.json").read_text())
        self.assertEqual(list(index["files"]), [valid.name])
        self.assertEqual(index["files"][valid.name]["run_attempt"], "1")
        self.assertEqual(index["publish_attempt"], "2")
        self.assertIn("-r42-a2-", index["tag"])
        self.assertFalse(index["missing"])

    def test_reject_different_sdk(self):
        self.change_archive(lambda data, info: info["sdk"].update(target="qualcommax"))
        with self.assertRaises(ValueError):
            verify_archive(self.path)

    @patch.dict("os.environ", SELECTED_PACKAGE="nginx", SELECTED_SDK_VERSION="main", SELECTED_ARCH="x86-64")
    def test_flat_single_artifact_download(self):
        from scripts.publish_release import publish_packages
        batch = self.root / "downloads"
        batch.mkdir()
        valid = self.archive("nginx", ["nginx-full", "nginx-ssl"])
        valid.rename(batch / valid.name)
        with patch("scripts.publish_release.publish") as mock:
            publish_packages(None, batch)
            mock.assert_called_once()
        self.assertIn("-r42-a1-", mock.call_args.args[2])
        self.assertEqual((batch / "verified" / valid.name).read_bytes(), (batch / valid.name).read_bytes())

    @patch.dict("os.environ", SELECTED_PACKAGE="ALL", SELECTED_SDK_VERSION="ALL", SELECTED_ARCH="ALL",
                GITHUB_RUN_ATTEMPT="2")
    def test_full_matrix_includes_each_combination_once_on_partial_retry(self):
        from scripts.build_matrix import matrix
        from scripts.publish_release import publish_packages
        from scripts.sdk_packages import enabled

        batch = self.root / "downloads"
        for row in matrix("ALL", "ALL", "ALL")["include"]:
            version, arch = row["sdk_version"], row["name"]
            attempt = "2" if (version, arch) == ("main", "aarch64") else "1"
            dest = batch / f"{version}-Packages-{arch}-a{attempt}"
            dest.mkdir(parents=True)
            config = set().union(*(enabled(Path(f)) for f in row["config_files"].split()))
            groups, targets = plan("all", arch, "ALL", config, config)
            info = {
                "schema_version": 2, "sources": [SOURCE],
                "repository": {"commit": "a"*40, "url": "https://github.com/test/project"},
                "github": {"run_id": "42", "run_attempt": attempt},
                "sdk": {"version": version, "target": row["openwrt_target"], "subtarget": row["openwrt_subtarget"],
                        "profile": row["openwrt_target_profile"], "sha256": "c"*64},
                "build": {"package_arch_name": arch, "package_selected_arch": "ALL", "package_selection": "all",
                          "compile_results": [{"target": t, "status": "success", "exit_code": 0} for t in targets]},
            }
            for name, spec in groups.items():
                members = []
                for pkg in spec["required"]:
                    suffix = f"_1.0_{arch}.ipk" if version in ("23.05", "24.10") else "-1.0.apk"
                    f = self.root / arch / "base" / (pkg + suffix)
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(b"package")
                    members.append((pkg, f))
                write_archive(dest, info, name, spec, members)
        with patch("scripts.publish_release.publish") as mock:
            publish_packages(None, batch)
            mock.assert_called_once()
        index = json.loads((batch / "verified/Packages.index.json").read_text())
        self.assertEqual(len(index["files"]), 56)
        self.assertEqual(sum(item["run_attempt"] == "2" for item in index["files"].values()), 6)
        self.assertIn("sdk-full-", index["tag"])

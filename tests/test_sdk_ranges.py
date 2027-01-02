"""Exercise real curl range handling with an interrupted local HTTP server."""

import hashlib
import os
import re
import subprocess
import tempfile
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from scripts.sdk_ranges import PROBE, download


DATA = bytes(range(256)) * 1024
BLOCK = 65536


class SnapshotDownloadTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name, "sdk.part")
        self.requests = []
        self.mode = "normal"
        case = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                start, end = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
                end = min(end, len(DATA) - 1)
                case.requests.append((start, self.headers.get("If-Range")))
                if case.mode == "ignore":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(DATA)))
                    self.end_headers()
                    return
                if case.mode == "stall":
                    time.sleep(2)
                    return
                mode = case.mode if start == PROBE else "normal"
                body = DATA[start:end+1]
                self.send_response(206)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("ETag", '"v2"' if mode == "changed" else '"v1"')
                first = start + 1 if mode == "misplaced" else start
                self.send_header("Content-Range", f"bytes {first}-{end}/{len(DATA)}")
                self.end_headers()
                self.wfile.write(body[:4096] if mode == "drop" else body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/snapshot"

    def test_interrupted_block_resumes_without_restarting_other_blocks(self):
        self.mode = "drop"
        download(self.url, self.path, 10, 3, 2, BLOCK)
        self.assertEqual(self.path.read_bytes(), DATA)
        self.assertEqual(self.requests[0], (0, None))
        self.assertCountEqual(self.requests[1:], [(s, '"v1"') for s in
                              [*range(PROBE, len(DATA), BLOCK), PROBE + 4096]])

    def test_resume_contiguous_checkpoint(self):
        self.path.write_bytes(DATA[:137])
        download(self.url, self.path, 5, 2, 1, BLOCK)
        self.assertEqual(self.requests[0], (137, None))
        self.assertEqual(self.path.read_bytes(), DATA)

    def test_no_holes_or_mixed_response_when_segment_is_invalid(self):
        for mode in ("changed", "misplaced", "ignore", "drop"):
            with self.subTest(mode=mode):
                self.mode = mode
                self.path.unlink(missing_ok=True)
                with self.assertRaises((OSError, ValueError)):
                    download(self.url, self.path, 5, 2, 1, BLOCK)
                self.assertEqual(self.path.read_bytes() if self.path.exists() else b"",
                                 b"" if mode == "ignore" else DATA[:PROBE])
                self.assertFalse(list(self.path.parent.glob("sdk-ranges-*")))

    def test_shared_deadline(self):
        self.mode = "stall"
        start = time.monotonic()
        with self.assertRaises(TimeoutError):
            download(self.url, self.path, 0.4, 20, 6, BLOCK)
        self.assertLess(time.monotonic() - start, 1.8)
        self.assertEqual(len(self.requests), 1)

    def shell(self, cmd, digest):
        # Route only the new transfer helper to the fixture. Keep the shell's
        # actual URL selection, output isolation and SHA-256 checks.
        env = dict(os.environ, RUNNER_TEMP=str(self.path.parent), TEST_URL=self.url,
                   EXPECTED_SDK_SHA256=digest, SDK_DOWNLOAD_RETRY_COUNT="1")
        return subprocess.run(["bash", "-c", """
            source scripts/SDK-script.sh
            python3() { command python3 "$1" "$TEST_URL" "${@:3}"; }
            SDK_ARCHIVE="$RUNNER_TEMP/sdk"
            base=https://downloads.openwrt.org/snapshots/targets/x86/64
            """ + cmd], env=env, capture_output=True, text=True, timeout=10, check=False)

    def test_archive_still_requires_signed_digest(self):
        for digest in ("0" * 64, hashlib.sha256(DATA).hexdigest()):
            result = self.shell('download_sdk "$base/openwrt-sdk-test.tar.zst"', digest)
            final = self.path.parent / "sdk"
            if digest.startswith("0000"):
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("SHA-256 did not match", result.stderr)
                self.assertFalse(final.exists())
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(final.read_bytes(), DATA)
            self.assertFalse(self.path.exists())

    def test_manifest_fallback_discards_incomplete_ranges(self):
        self.mode = "changed"
        result = self.shell("""
            download_http_file() {
                [ ! -e "$2.ranges" ] && [ ! -e "$2" ] || return 1
                printf 'complete' > "$2"
            }
            download_checksum_manifest "$base/sha256sums" "$RUNNER_TEMP/sums"
        """, "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.requests)
        self.assertEqual((self.path.parent / "sums").read_text(), "complete")

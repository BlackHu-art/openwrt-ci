"""Fetch a snapshot in bounded HTTP ranges. The caller still verifies GPG / SHA-256."""

import concurrent.futures
import re
import subprocess
import sys
import tempfile
import time
from email.parser import BytesHeaderParser
from pathlib import Path
from threading import Event


WORKERS = 4
PROBE = 32 * 1024


def fetch(url, start, end, dest, deadline, request_timeout, retries, stop, identity=None):
    """Complete one inclusive range. Keep only the prefix of a validated 206 response."""
    pos = start
    part = dest.with_suffix(".part")
    for attempt in range(retries):
        remaining = deadline - time.monotonic()
        if remaining < 0.1 or stop.is_set():
            raise TimeoutError(f"range {pos}-{end} stopped")
        dest.unlink(missing_ok=True)
        args = ["curl", "-fsSL", "--http1.1", "--proto-redir", "=https",
                "--connect-timeout", "20", "--max-time", f"{min(remaining, request_timeout):.3f}",
                "--speed-limit", "1024", "--speed-time", "30",
                "--range", f"{pos}-{end}", "--max-filesize", str(end - pos + 1),
                "--dump-header", "-", "--output", str(dest)]
        if identity:
            args += ["--header", "If-Range: " + identity[1]]
        result = subprocess.run([*args, url], stdout=subprocess.PIPE, check=False)
        # Discard proxy / redirect headers and never append a full 200 response.
        headers = result.stdout.strip().replace(b"\r\n", b"\n").split(b"\n\n")[-1]
        status, _, fields = headers.partition(b"\n")
        if re.match(rb"HTTP/\S+ (200|404|416)\b", status):
            raise ValueError("range rejected or snapshot changed")
        if re.match(rb"HTTP/\S+ 206\b", status):
            h = BytesHeaderParser().parsebytes(fields)
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", h.get("Content-Range", ""))
            etag = h.get("ETag", "")
            if not match or not re.fullmatch(r'"[!#-~]+"', etag):
                raise ValueError("missing range or strong ETag")
            first, last, total = map(int, match.groups())
            if first != pos or last != min(total - 1, end) or first > last or total > 2**31:
                raise ValueError("unexpected Content-Range")
            if identity and identity != (total, etag):
                raise ValueError("snapshot changed during transfer")
            identity = total, etag
            size = dest.stat().st_size if dest.exists() else 0
            if size > last - pos + 1:
                raise ValueError("oversized segment")
            if size and result.returncode in (0, 18, 28, 56):
                with part.open("ab") as output:
                    output.write(dest.read_bytes())
                dest.unlink()
                pos += size
                if pos == last + 1:
                    return identity
        if attempt + 1 < retries:
            stop.wait(min(1 + attempt, 5, max(0, deadline - time.monotonic())))
    raise OSError(f"range {pos}-{end} still incomplete after {retries} attempts")


def download(url, path, timeout, request_timeout, retries, block):
    """Append complete segments in order, leaving a contiguous checkpoint on failure."""
    stop = Event()
    deadline = time.monotonic() + timeout
    offset = path.stat().st_size if path.exists() else 0
    with tempfile.TemporaryDirectory(dir=path.parent, prefix="sdk-ranges-") as tmp:
        def segment(start, size, identity=None):
            dest = Path(tmp, str(start))
            return fetch(url, start, start + size - 1, dest, deadline, request_timeout,
                         retries, stop, identity)

        def append(out, start):
            part = Path(tmp, str(start) + ".part")
            out.write(part.read_bytes())
            part.unlink()

        identity = segment(offset, min(PROBE, block))
        total, _ = identity
        print(f"Snapshot ranges: {offset}/{total} bytes, {WORKERS} workers", file=sys.stderr)

        def fetch_block(start):
            segment(start, min(block, total - start), identity)
            return start

        with path.open("ab") as out, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            append(out, offset)
            # Workers can continue past one slow segment. map yields in file order.
            try:
                for start in pool.map(fetch_block, range(out.tell(), total, block)):
                    append(out, start)
                    if out.tell() // (64 << 20) != start // (64 << 20):
                        print(f"Snapshot ranges: {out.tell()}/{total} bytes", file=sys.stderr)
                if out.tell() != total:
                    raise ValueError("incomplete snapshot")
            finally:
                stop.set()


if __name__ == "__main__":
    try:
        download(sys.argv[1], Path(sys.argv[2]), *map(int, sys.argv[3:]))
    except (ValueError, OSError) as error:
        print(f"Snapshot ranges unavailable: {error}", file=sys.stderr)
        sys.exit(1)

"""Small GitHub.com Releases client. Stream large assets and serialize changes."""

import http.client
import json
import os
import time
from urllib.parse import quote, urlencode


class GitHubError(RuntimeError):
    def __init__(self, status, message, headers):
        super().__init__(f"GitHub HTTP {status}: {message[:240]}")
        self.status = status
        self.delay = int(headers.get("Retry-After", "0"))
        if headers.get("X-RateLimit-Remaining") == "0":
            reset = int(headers.get("X-RateLimit-Reset", "0"))
            self.delay = max(self.delay, reset - int(time.time()) + 2)
        if status in (403, 429) and "rate limit" in message.lower() and not self.delay:
            self.delay = 60
        self.transient = status in (408, 429) or status >= 500 or self.delay > 0


NETWORK = (http.client.HTTPException, OSError)


class GitHub:
    def __init__(self):
        self.prefix = "/repos/" + os.environ["GITHUB_REPOSITORY"] + "/releases"
        self.headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                        "User-Agent": "openwrt-ci", "Accept": "application/vnd.github+json"}
        self.next_write = 0

    def _request(self, method, path, data=None, file=None):
        if method != "GET":
            time.sleep(max(0, self.next_write - time.monotonic()))
            self.next_write = time.monotonic() + 1
        headers = self.headers.copy()
        server = "uploads.github.com" if file else "api.github.com"
        conn = http.client.HTTPSConnection(server, timeout=900 if file else 60)
        try:
            if file:
                headers.update({"Content-Type": "application/octet-stream", "Content-Length": str(file.stat().st_size)})
                with file.open("rb") as stream:
                    conn.request(method, self.prefix + path, stream, headers)
            else:
                headers["Content-Type"] = "application/json"
                conn.request(method, self.prefix + path, json.dumps(data).encode() if data else None, headers)
            resp = conn.getresponse()
            raw = resp.read()
            if not 200 <= resp.status < 300:
                raise GitHubError(resp.status, raw.decode(errors="replace"), resp.headers)
            return json.loads(raw) if raw else None
        finally:
            conn.close()

    def request(self, method, path, data=None):
        # Uploads and release creation are reconciled separately before retrying.
        for attempt in range(5):
            try:
                return self._request(method, path, data)
            except (GitHubError, *NETWORK) as exc:
                if isinstance(exc, GitHubError):
                    if method == "DELETE" and exc.status == 404:
                        return
                    if not exc.transient:
                        raise
                if attempt == 4:
                    raise
                delay = max(2 ** (attempt + 1), getattr(exc, "delay", 0))
                print(f"::warning::{method} {path}: {exc}. Retry in {delay}s", flush=True)
                time.sleep(delay)

    def release(self, tag):
        path = "/tags/" + quote(tag, safe="")
        try:
            return self.request("GET", path)
        except GitHubError as exc:
            if exc.status != 404:
                raise
        data = {"tag_name": tag, "target_commitish": os.environ["GITHUB_SHA"], "name": tag,
                "body": "首次发布尚未完成，请等待文件校验。", "make_latest": "false"}
        try:
            return self._request("POST", "", data)
        except (GitHubError, *NETWORK):
            # An interrupted create may already have succeeded.
            return self.request("GET", path)

    def assets(self, release):
        items, page = [], 1
        while True:
            batch = self.request("GET", f"/{release}/assets?per_page=100&page={page}")
            items.extend(batch)
            if len(batch) < 100:
                return items
            page += 1

    def upload(self, release, file, name):
        return self._request("POST", f"/{release}/assets?" + urlencode({"name": name}), file=file)

    def rename(self, asset, name):
        return self.request("PATCH", f"/assets/{asset}", {"name": name})

    def edit(self, release, title, body):
        return self.request("PATCH", f"/{release}", {"name": title, "body": body})

    def delete(self, asset):
        self.request("DELETE", f"/assets/{asset}")

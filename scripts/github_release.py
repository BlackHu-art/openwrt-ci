"""Create-only GitHub.com releases with streamed assets and verified commit tags."""

import http.client
import json
import os
import re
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
        self.prefix = "/repos/" + os.environ["GITHUB_REPOSITORY"]
        self._draft = None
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
        except (GitHubError, *NETWORK, ValueError) as exc:
            exc.add_note(f"{method} {self.prefix}{path}")
            raise
        finally:
            conn.close()

    def _get(self, path, wait_visible=False):
        # Retry reads, including brief propagation delays for newly published tags.
        for attempt in range(5):
            try:
                return self._request("GET", path)
            except (GitHubError, *NETWORK) as exc:
                if isinstance(exc, GitHubError) and not (exc.transient or wait_visible and exc.status == 404):
                    raise
                if attempt == 4:
                    raise
                self._backoff("GET", path, attempt, exc)

    @staticmethod
    def _backoff(method, path, attempt, exc):
        delay = max(2 ** (attempt + 1), getattr(exc, "delay", 0))
        print(f"::warning::{method} {path}: {exc!r}. Recheck in {delay}s", flush=True)
        time.sleep(delay)

    def _pages(self, path):
        page = 1
        while True:
            batch = self._get(f"{path}?per_page=100&page={page}")
            yield from batch
            if len(batch) < 100:
                return
            page += 1

    def _check_available(self, tag, owned_id=None):
        # GET by tag alone does not cover drafts.
        for release in self._pages("/releases"):
            if ((release.get("tag_name") or "").casefold() == tag.casefold()
                    and (owned_id is None or release.get("id") != owned_id)):
                raise ValueError(f"Release or draft already exists for {tag}")

    @staticmethod
    def _metadata(tag, title, body, sha, draft):
        return {"tag_name": tag, "target_commitish": sha, "draft": draft, "make_latest": "false",
                "name": title, "body": body}

    @staticmethod
    def _check_release(item, rid, tag, sha, draft):
        # Some draft responses use a temporary, untagged name. Never accept it for a public release.
        actual = item.get("tag_name")
        temporary = draft and (not actual or actual.startswith("untagged-"))
        if (item.get("id") != rid or item.get("draft") is not draft or (actual != tag and not temporary)
                or item.get("target_commitish") != sha):
            raise ValueError(f"Unexpected release identity or state for {rid} ({tag} at {sha}, draft={draft})")

    @staticmethod
    def _check_ref(item, tag, sha):
        obj = item.get("object", {})
        if item.get("ref") != "refs/tags/" + tag or obj.get("type") != "commit" or obj.get("sha") != sha:
            raise ValueError(f"Expected refs/tags/{tag} to point to commit {sha}")

    def create_draft(self, tag, title, body, sha):
        if self._draft is not None:
            raise ValueError("This client already owns a draft")
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or sha != os.environ["GITHUB_SHA"]:
            raise ValueError("Release must use the exact workflow commit")
        try:
            self._get("/git/ref/tags/" + quote(tag, safe=""))
        except GitHubError as exc:
            if exc.status != 404:
                raise
        else:
            raise ValueError(f"Tag already exists: {tag}")
        self._check_available(tag)
        # Never replay an ambiguous POST or adopt a draft found via search.
        draft = self._request("POST", "/releases", self._metadata(tag, title, body, sha, True))
        rid = draft["id"]
        if type(rid) is not int or rid <= 0:
            raise ValueError("Missing draft ID")
        self._check_release(draft, rid, tag, sha, True)
        self._draft = (rid, tag, sha)
        return draft

    def assets(self, release):
        return list(self._pages(f"/releases/{release}/assets"))

    def upload(self, release, file, name):
        if not self._draft or release != self._draft[0]:
            raise ValueError(f"Cannot upload to unowned release {release}")
        self._check_release(self._get(f"/releases/{release}", wait_visible=True), *self._draft, True)
        return self._request("POST", f"/releases/{release}/assets?" + urlencode({"name": name}), file=file)

    def publish_draft(self, release_id, tag, title, body, sha):
        if self._draft != (release_id, tag, sha):
            raise ValueError(f"Cannot publish unowned release {release_id} or change its commit")
        self._check_available(tag, release_id)
        path = f"/releases/{release_id}"
        self._check_release(self._get(path), release_id, tag, sha, True)

        # target_commitish alone is ignored for an existing ref. Create-only closes
        # the race with another publisher, even when both builds have the same SHA.
        ref = self._request("POST", "/git/refs", {"ref": "refs/tags/" + tag, "sha": sha})
        self._check_ref(ref, tag, sha)
        self._draft = None
        data = self._metadata(tag, title, body, sha, False)
        slug = quote(tag, safe="")
        for attempt in range(5):
            try:
                published = self._request("PATCH", path, data)
                break
            except (GitHubError, *NETWORK) as exc:
                if isinstance(exc, GitHubError) and not exc.transient:
                    raise
                # Never replay a PATCH that may already have published the release.
                self._backoff("PATCH", path, attempt, exc)
                published = self._get(path)
                if published.get("draft") is False:
                    break
                if attempt == 4:
                    raise
                self._check_release(published, release_id, tag, sha, True)
                self._check_ref(self._get("/git/ref/tags/" + slug, wait_visible=True), tag, sha)
        self._check_release(published, release_id, tag, sha, False)
        result = self._get("/releases/tags/" + slug, wait_visible=True)
        self._check_release(result, release_id, tag, sha, False)
        self._check_ref(self._get("/git/ref/tags/" + slug, wait_visible=True), tag, sha)
        return result

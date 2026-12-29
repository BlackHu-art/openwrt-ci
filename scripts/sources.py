"""Pin the firmware, its feeds and the custom package checkouts independently."""

import json
import re
import sys
from pathlib import Path

LOCK = json.loads(Path(__file__).with_suffix(".json").read_text())


def revision(kind, url, branch):
    key = f"{url.removesuffix('.git')}@{branch}"
    sha = LOCK[kind].get(key, "")
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError(f"Missing or invalid {kind} revision for {key} in scripts/sources.json")
    return sha


def pinned_feeds(text):
    lines = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            lines.append(line)
            continue
        method, name, origin = line.split()
        if method != "src-git" or "^" in origin:
            raise ValueError(f"Review new feed syntax before updating lock: {line}")
        url, _, branch = origin.partition(";")
        commit = revision("feeds", url, branch or "HEAD")
        lines.append(f"src-git {name} {url}^{commit}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if sys.argv[1] == "feeds":
        print(pinned_feeds(Path(sys.argv[2]).read_text()), end="")
    else:
        print(revision(*sys.argv[1:]))

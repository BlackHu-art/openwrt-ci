"""Names are derived from the workflow, never entered as an existing Git ref."""

import datetime
import hashlib
import os
import re
from zoneinfo import ZoneInfo

from .build_matrix import VERSIONS, matrix
from .sdk_packages import normalize_selection

# group -> (artifact prefix, kernel series)
GROUPS = {
    "IPQ60XX": ("IPQ60XX", "6.12"),
    "IPQ807X": ("IPQ807X", "6.12"),
    "x86-64": ("x86.64", "6.12"),
    "x86-64-disk": ("x86.64", "6.12"),
    **{f"JDCloud-{k}": ("Arthur.Athena", k) for k in ("6.12", "6.18")},
    **{f"JDCloud-NoWiFi-{k}": ("Arthur.Athena.Taiyi.NoWiFi", k) for k in ("6.12", "6.18")},
}
SDK_FULL = "sdk-full-" + "_".join(reversed(VERSIONS))


def inventory_digest(files):
    rows = (f"{item['sha256']}  {item['size']}  {name}\n" for name, item in sorted(files.items()))
    return hashlib.sha256("".join(rows).encode()).hexdigest()


def identity():
    run, attempt, commit = (os.environ[key] for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA"))
    if not (re.fullmatch("[1-9][0-9]*", run) and re.fullmatch("[1-9][0-9]*", attempt)
            and re.fullmatch("[0-9a-f]{40}", commit)):
        raise ValueError("Invalid workflow identity")
    return run, attempt, commit


def new_tag(stem):
    run, attempt, commit = identity()
    date = datetime.datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")
    return f"{stem}-{date}-r{run}-a{attempt}-{commit[:12]}"


def firmware_tag(group, prefix, kernel):
    expected, series = GROUPS[group]
    if prefix != expected or not re.fullmatch(re.escape(series) + r"\.[0-9]+", kernel):
        raise ValueError(f"Incompatible firmware group {group}, {prefix}, {kernel}")
    return new_tag(f"fw-{group}-k{kernel}")


def packages_tag(version, arch, package):
    package = normalize_selection(package)
    matrix(version, arch, package)  # Validate all three inputs before using them in a Git ref.
    full = version == arch == "ALL" and package == "all"
    return new_tag(SDK_FULL if full else f"sdk-part-{version}-{arch}-{package}")

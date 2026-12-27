#!/usr/bin/env bash
set -Eeuo pipefail

# Run in bin/targets/<board>/<subtarget> after applying the release filenames.
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHONPATH="$repo_root" python3 -m scripts.firmware check "$@"

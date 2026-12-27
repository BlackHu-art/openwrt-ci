#!/usr/bin/env bash
set -Eeuo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export RUNNER_TEMP="$work" SDK_ROOT="$work/sdk"
source "$repo/scripts/SDK-script.sh"
PACKAGE_SELECTION=all
PACKAGE_ARCH_NAME=aarch64
PACKAGE_SELECTED_ARCH=ALL
theme_dir="$SDK_ROOT/feeds/luci/themes/luci-theme-argon"
mkdir -p "$theme_dir"
printf 'built-in\n' > "$theme_dir/Makefile"
# Replace only the two network boundaries. Each successful fetch leaves a directory.
git_sparse_clone() { :; }
git_clone_package_repo() { mkdir -p "$3"; }
remove_builtin_packages
load_custom_packages
if [ ! -e "$theme_dir/Makefile" ] || compgen -G "$SDK_ROOT/package/*argon*" || compgen -G "$SDK_ROOT/package/*aurora*"; then
  echo "ARM in the dual-architecture build touched shared theme sources" >&2
  exit 1
fi
[ -d "$SDK_ROOT/package/lucky" ]
PACKAGE_SELECTED_ARCH=aarch64
remove_builtin_packages
load_custom_packages
[ ! -e "$theme_dir" ]
for name in luci-theme-{argon,aurora} luci-app-{argon,aurora}-config; do
  [ -d "$SDK_ROOT/package/$name" ]
done
echo 'PASS ARM only fetches themes when selected to build them'

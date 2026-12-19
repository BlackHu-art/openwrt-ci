#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
test_root="$(mktemp -d)"
trap 'rm -rf "$test_root"' EXIT
RUNNER_TEMP="$test_root"
SDK_ROOT="$test_root/sdk"
GIT_CLONE_RETRY_COUNT=3
source "$repo_root/scripts/SDK-script.sh"
mkdir -p "$SDK_ROOT/scripts" "$SPARSE_ROOT"
cd "$SDK_ROOT"
sleep() { :; }

git() {
  case "$1" in
    clone)
      local target="${!#}"
      echo clone >> "$test_root/attempts"
      [ ! -e "$target" ] || return 1
      mkdir -p "$target"
      if [ "$(wc -l < "$test_root/attempts")" -eq 1 ]; then
        touch "$target/incomplete"
        return 128
      fi
      touch "$target/Makefile"
      ;;
    sparse-checkout)
      touch incomplete
      return 128
      ;;
    -C)
      [ -f "$2/Makefile" ] || return 1
      echo abc123
      ;;
    *) return 1 ;;
  esac
}

git_clone_package_repo https://example.invalid/gecoosac main "$SDK_ROOT/package/gecoosac" Makefile
[ "$(wc -l < "$test_root/attempts")" -eq 2 ]
[ "$(wc -l < "$SOURCE_REVISIONS_FILE")" -eq 1 ]
echo 'PASS failed clone retries cleanly and records only the successful checkout'

: > "$test_root/attempts"
if git_sparse_clone master https://example.invalid/packages feeds/packages lang/golang; then
  echo 'Expected checkout failures to stop the build' >&2
  exit 1
fi
[ "$(wc -l < "$test_root/attempts")" -eq 3 ]
[ "$(wc -l < "$SOURCE_REVISIONS_FILE")" -eq 1 ]
[ ! -e "$SPARSE_ROOT/packages-master" ]
echo 'PASS repeated sparse checkout failure stops without publishing a revision'

cat > scripts/feeds <<'EOF'
#!/usr/bin/env bash
set -eu
[ "$*" = 'update -a' ]
echo update >> attempts
# OpenWrt skips fetching a pinned revision if the previous clone left .git.
[ ! -d feeds/telephony/.git ] || exit 0
mkdir -p feeds/telephony/.git
[ "$(wc -l < attempts)" -gt 1 ] || exit 1
touch feeds/telephony/pinned
EOF
chmod +x scripts/feeds
update_feeds_with_retry
[ -f feeds/telephony/pinned ]
[ "$(wc -l < attempts)" -eq 2 ]
echo 'PASS feed update retries without reusing a partial pinned repository'

printf '#!/usr/bin/env bash\necho failed >> failures\nexit 1\n' > scripts/feeds
if update_feeds_with_retry; then exit 1; fi
[ -f feeds/telephony/pinned ]
rm -rf feeds
: > failures
if update_feeds_with_retry; then exit 1; fi
[ "$(wc -l < failures)" -eq 3 ]
echo 'PASS existing feeds are preserved and exhausted retries return failure'

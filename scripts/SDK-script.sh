#!/usr/bin/env bash
set -Eeuo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/source-retry.sh"

PACKAGES_REPO="${PACKAGES_REPO:-https://github.com/laipeng668/packages}"
GOLANG_REF="${GOLANG_REF:-master}"
FRP_REF="${FRP_REF:-frp-binary}"
NGINX_REF="${NGINX_REF:-nginx}"
LUCI_REPO="${LUCI_REPO:-https://github.com/laipeng668/luci}"
FRP_LUCI_REF="${FRP_LUCI_REF:-frp}"
GECOOSAC_REPO="${GECOOSAC_REPO:-https://github.com/laipeng668/luci-app-gecoosac}"
GECOOSAC_REF="${GECOOSAC_REF:-main}"
ARGON_REPO="${ARGON_REPO:-https://github.com/jerrykuku/luci-theme-argon}"
ARGON_REF="${ARGON_REF:-master}"
ARGON_CONFIG_REPO="${ARGON_CONFIG_REPO:-https://github.com/jerrykuku/luci-app-argon-config}"
ARGON_CONFIG_REF="${ARGON_CONFIG_REF:-master}"
AURORA_REPO="${AURORA_REPO:-https://github.com/eamonxg/luci-theme-aurora}"
AURORA_REF="${AURORA_REF:-master}"
AURORA_CONFIG_REPO="${AURORA_CONFIG_REPO:-https://github.com/eamonxg/luci-app-aurora-config}"
AURORA_CONFIG_REF="${AURORA_CONFIG_REF:-master}"
OPENLIST2_REPO="${OPENLIST2_REPO:-https://github.com/laipeng668/luci-app-openlist2}"
OPENLIST2_REF="${OPENLIST2_REF:-main}"
LUCKY_REPO="${LUCKY_REPO:-https://github.com/gdy666/luci-app-lucky}"
LUCKY_REF="${LUCKY_REF:-main}"
OPENWRT_TARGET="${OPENWRT_TARGET:-x86}"
OPENWRT_SUBTARGET="${OPENWRT_SUBTARGET:-64}"
OPENWRT_TARGET_PROFILE="${OPENWRT_TARGET_PROFILE:-}"
OPENWRT_DOWNLOADS_BASE_URL="${OPENWRT_DOWNLOADS_BASE_URL:-https://downloads.openwrt.org}"
OPENWRT_SDK_VERSION="${OPENWRT_SDK_VERSION:-${SDK_VERSION:-main}}"
OPENWRT_SDK_BASE_URL="${OPENWRT_SDK_BASE_URL:-}"
SDK_URL="${SDK_URL:-}"
SDK_SHA256="${SDK_SHA256:-}"
SDK_METADATA_REFRESH="${SDK_METADATA_REFRESH:-false}"
SDK_METADATA_RETRY_COUNT="${SDK_METADATA_RETRY_COUNT:-3}"
SDK_DOWNLOAD_TIMEOUT="${SDK_DOWNLOAD_TIMEOUT:-3600}"
SDK_DOWNLOAD_REQUEST_TIMEOUT="${SDK_DOWNLOAD_REQUEST_TIMEOUT:-1800}"
SDK_DOWNLOAD_RETRY_COUNT="${SDK_DOWNLOAD_RETRY_COUNT:-12}"
OPENWRT_SIGNING_KEY_FINGERPRINT="${OPENWRT_SIGNING_KEY_FINGERPRINT:-8A8BC12F46B836C0F9CDB36F1D53D1877742E911}"
PACKAGE_CONFIG_FILES="${PACKAGE_CONFIG_FILES:-${CONFIG_FILES:-configs/x86-64.config configs/Packages.config}}"
unset CONFIG_FILES
RUNNER_TEMP="${RUNNER_TEMP:-/tmp}"
SDK_ROOT="${SDK_ROOT:-$RUNNER_TEMP/openwrt-sdk}"
SDK_CACHE_DIR="${SDK_CACHE_DIR:-$RUNNER_TEMP/openwrt-sdk-cache}"
OUTPUT_DIR="${OUTPUT_DIR:-${GITHUB_WORKSPACE:-$PWD}/artifacts/packages}"
PACKAGE_ARCH_NAME="${PACKAGE_ARCH_NAME:-$OPENWRT_TARGET-$OPENWRT_SUBTARGET}"
PACKAGE_SELECTED_ARCH="${PACKAGE_SELECTED_ARCH:-$PACKAGE_ARCH_NAME}"
PACKAGE_SELECTION="${PACKAGE_SELECTION:-${PACKAGE_NAME:-all}}"
SDK_ARCHIVE="$RUNNER_TEMP/openwrt-sdk.tarball"
SPARSE_ROOT="$RUNNER_TEMP/openwrt-sparse-clone"
WORKSPACE="${GITHUB_WORKSPACE:-$PWD}"
OPENWRT_SIGNING_KEY="${OPENWRT_SIGNING_KEY:-$WORKSPACE/keys/openwrt-build-system-1D53D1877742E911.asc}"
SOURCE_REVISIONS_FILE="$RUNNER_TEMP/package-source-revisions.tsv"
CONFIG_REVISIONS_FILE="$RUNNER_TEMP/package-config-revisions.tsv"
COMPILE_RESULTS_FILE="$RUNNER_TEMP/package-compile-results.tsv"
BUILD_INFO_FILE="$RUNNER_TEMP/package-BUILDINFO.json"

COMPILE_TARGETS=()
CONFIG_FILE_LIST=()
SDK_PACKAGES="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/sdk_packages.py"
SDK_RANGES="${SDK_PACKAGES%/*}/sdk_ranges.py"
PACKAGE_PLAN="$RUNNER_TEMP/package-plan.json"
REQUESTED_CONFIG="$RUNNER_TEMP/package-requested.config"
COMPILE_FAILURE_COUNT=0
ARTIFACT_COLLECTION_FAILED=0

log() {
  printf '\n==> %s\n' "$*" >&2
}

die() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

is_true() {
  case "${1,,}" in
    1 | true | yes | on)
      return 0
      ;;
    "" | 0 | false | no | off)
      return 1
      ;;
    *)
      die "Invalid boolean value: $1"
      ;;
  esac
}

normalize_package_selection() {
  python3 "$SDK_PACKAGES" normalize "${1:-all}"
}

normalize_sdk_version() {
  local version="${1:-main}"

  version="${version,,}"
  case "$version" in
    "" | main | snapshot | snapshots | master)
      printf 'main\n'
      ;;
    23.05 | 24.10 | 25.12)
      printf '%s\n' "$version"
      ;;
    *)
      die "Unsupported OPENWRT_SDK_VERSION: ${1:-} (supported: main, 23.05, 24.10, 25.12)"
      ;;
  esac
}

load_inline_target_profile() {
  local profile="${1:-}"

  [ -n "$profile" ] || return 0

  case "$profile" in
    rax3000m | cmcc-rax3000m | cmcc_rax3000m)
      [ "$OPENWRT_TARGET" = mediatek ] && [ "$OPENWRT_SUBTARGET" = filogic ] ||
        die "OPENWRT_TARGET_PROFILE=$profile requires OPENWRT_TARGET=mediatek and OPENWRT_SUBTARGET=filogic"
      cat >> "$SDK_ROOT/.config" <<'EOF'
CONFIG_TARGET_mediatek=y
CONFIG_TARGET_mediatek_filogic=y
CONFIG_TARGET_mediatek_filogic_DEVICE_cmcc_rax3000m=y
EOF
      ;;
    *)
      die "Unsupported OPENWRT_TARGET_PROFILE: $profile (supported: rax3000m)"
      ;;
  esac
}

selection_is_all() {
  [ "$PACKAGE_SELECTION" = all ]
}

selection_is() {
  [ "$PACKAGE_SELECTION" = "$1" ]
}

selection_in() {
  local package_name

  selection_is_all && return 0

  for package_name in "$@"; do
    selection_is "$package_name" && return 0
  done

  return 1
}

download_http_file() {
  local url="$1"
  local output="${2:--}"
  local max_time="${3:-120}"
  local temporary_file
  local exit_code=0
  local remaining
  local fallback_retries=(--retry 2 --retry-all-errors --retry-max-time "$max_time")

  if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ]; then
    remaining=$((SDK_DOWNLOAD_DEADLINE - SECONDS))
    [ "$remaining" -gt 0 ] || return 1
    [ "$max_time" -le "$remaining" ] || max_time="$remaining"
    # Snapshot refreshes share the archive deadline. Their outer retry loop
    # handles retries so curl cannot start another request beyond the budget.
    fallback_retries=()
  fi

  temporary_file="$(mktemp "$RUNNER_TEMP/openwrt-download.XXXXXX")" || return 1
  if curl -fLsS \
    --connect-timeout 20 \
    --max-time "$max_time" \
    --speed-limit 1024 \
    --speed-time 60 \
    "$url" -o "$temporary_file"; then
    :
  else
    exit_code=$?
    if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ]; then
      remaining=$((SDK_DOWNLOAD_DEADLINE - SECONDS))
      if [ "$remaining" -le 0 ]; then
        rm -f "$temporary_file"
        return 1
      fi
      [ "$max_time" -le "$remaining" ] || max_time="$remaining"
    fi
    log "Download failed (curl exit $exit_code); retry using HTTP/1.1: $url"
    # Some successful responses (e.g. HTTP 304) leave curl's output untouched.
    # Never allow fallback to reuse bytes from the failed first transfer.
    : > "$temporary_file" || { rm -f "$temporary_file"; return 1; }
    if curl -fLsS \
      --http1.1 \
      "${fallback_retries[@]}" \
      --connect-timeout 20 \
      --max-time "$max_time" \
      --speed-limit 1024 \
      --speed-time 60 \
      "$url" -o "$temporary_file"; then
      :
    else
      exit_code=$?
      rm -f "$temporary_file"
      return "$exit_code"
    fi
  fi

  # Emit metadata only after a successful transfer, never its partial output.
  if [ "$output" = - ]; then
    exit_code=0
    cat "$temporary_file" || exit_code=$?
    rm -f "$temporary_file"
    return "$exit_code"
  fi
  if ! mv "$temporary_file" "$output"; then
    rm -f "$temporary_file"
    return 1
  fi
}

resolve_sdk_url() {
  local base="$1" manifest="$2" sdk_href
  sdk_href="$(awk '$2 ~ /^\*?openwrt-sdk-[^/]+\.tar\.(xz|zst|gz)$/ {
    name = $2; sub(/^\*/, "", name); print name; exit
  }' "$manifest")" || return 1
  [ -n "$sdk_href" ] || die "OpenWrt SDK archive was not found at $base"
  printf '%s/%s\n' "${base%/}" "$sdk_href"
}

resolve_sdk_base_url() {
  local release_version
  local sdk_version

  if [ -n "$OPENWRT_SDK_BASE_URL" ]; then
    printf '%s\n' "$OPENWRT_SDK_BASE_URL"
    return
  fi

  sdk_version="$(normalize_sdk_version "$OPENWRT_SDK_VERSION")" || return 1
  if [ "$sdk_version" = main ]; then
    printf '%s/snapshots/targets/%s/%s\n' "${OPENWRT_DOWNLOADS_BASE_URL%/}" "$OPENWRT_TARGET" "$OPENWRT_SUBTARGET"
    return
  fi

  release_version="$(resolve_latest_release_version "$sdk_version")" || return 1
  printf '%s/releases/%s/targets/%s/%s\n' "${OPENWRT_DOWNLOADS_BASE_URL%/}" "$release_version" "$OPENWRT_TARGET" "$OPENWRT_SUBTARGET"
}

resolve_latest_release_version() {
  local release_version
  local series="$1"

  if ! release_version="$(
    download_http_file "${OPENWRT_DOWNLOADS_BASE_URL%/}/.versions.json" |
      python3 -c '
import json
import re
import sys

versions = json.load(sys.stdin)["versions_list"]
if not isinstance(versions, list) or not all(isinstance(v, str) for v in versions):
    raise ValueError("versions_list must be a list of version strings")
releases = [v for v in versions if re.fullmatch(re.escape(sys.argv[1]) + r"(?:\.[0-9]+)?", v)]
if releases:
    print(max(releases, key=lambda v: tuple(int(n) for n in v.split("."))))
' "$series"
  )"; then
    die "Unable to download or parse OpenWrt release metadata: ${OPENWRT_DOWNLOADS_BASE_URL%/}/.versions.json"
  fi

  [ -n "$release_version" ] || die "OpenWrt release series was not found: $series"
  printf '%s\n' "$release_version"
}

sdk_archive_name() {
  local resolved_url="${1%%\?*}"
  local archive_name

  archive_name="$(basename "$resolved_url")"
  [ -n "$archive_name" ] && [ "$archive_name" != . ] && [ "$archive_name" != / ] ||
    die "Unable to determine SDK archive name from URL: $1"
  printf '%s\n' "$archive_name"
}

normalize_sha256() {
  local checksum="${1,,}"

  [[ "$checksum" =~ ^[0-9a-f]{64}$ ]] || die "Invalid SDK SHA-256: $1"
  printf '%s\n' "$checksum"
}

verify_openwrt_checksum_manifest() {
  local checksum_file="$1"
  local checksum_signature="$2"
  local key_details
  local keyring_file
  local primary_fingerprint
  local primary_key_count
  local verification_home

  [ -f "$OPENWRT_SIGNING_KEY" ] ||
    die "Trusted OpenWrt signing key was not found: $OPENWRT_SIGNING_KEY"
  command -v gpg >/dev/null 2>&1 || die "gpg command was not found"
  command -v gpgv >/dev/null 2>&1 || die "gpgv command was not found"

  verification_home="$(mktemp -d "$RUNNER_TEMP/openwrt-gpgv-home.XXXXXX")"
  chmod 700 "$verification_home"
  if ! key_details="$(
    gpg --homedir "$verification_home" --batch --with-colons --import-options show-only --import "$OPENWRT_SIGNING_KEY" 2>/dev/null
  )"; then
    rm -rf "$verification_home"
    die "Unable to inspect trusted OpenWrt signing key: $OPENWRT_SIGNING_KEY"
  fi
  primary_fingerprint="$(
    printf '%s\n' "$key_details" |
      awk -F: '$1 == "fpr" { print toupper($10); exit }'
  )"
  primary_key_count="$(
    printf '%s\n' "$key_details" |
      awk -F: '$1 == "pub" { count++ } END { print count + 0 }'
  )"
  if [ "$primary_key_count" -ne 1 ] || [ "$primary_fingerprint" != "${OPENWRT_SIGNING_KEY_FINGERPRINT^^}" ]; then
    rm -rf "$verification_home"
    die "Unexpected OpenWrt signing key identity: ${primary_fingerprint:-missing} ($primary_key_count primary keys)"
  fi

  keyring_file="$(mktemp "$RUNNER_TEMP/openwrt-signing-keyring.XXXXXX.gpg")"
  if ! gpg --homedir "$verification_home" --batch --yes --dearmor --output "$keyring_file" "$OPENWRT_SIGNING_KEY"; then
    rm -f "$keyring_file"
    rm -rf "$verification_home"
    die "Unable to create the trusted OpenWrt signing keyring"
  fi
  if ! gpgv --homedir "$verification_home" --keyring "$keyring_file" "$checksum_signature" "$checksum_file"; then
    rm -f "$keyring_file"
    rm -rf "$verification_home"
    die "OpenWrt sha256sums signature verification failed"
  fi
  rm -f "$keyring_file"
  rm -rf "$verification_home"
}

extract_sdk_checksum() {
  local archive_name="$2"
  local checksum
  local checksum_file="$1"
  local checksum_source="${3:-$checksum_file}"
  local match_count

  checksum="$(
    awk -v archive_name="$archive_name" '
      $2 == archive_name || $2 == "*" archive_name { print tolower($1) }
    ' "$checksum_file"
  )"
  match_count="$(printf '%s\n' "$checksum" | sed '/^$/d' | wc -l)"
  [ "$match_count" -eq 1 ] ||
    die "Expected exactly one checksum for $archive_name in $checksum_source, found $match_count"
  normalize_sha256 "$checksum"
}

resolve_signed_sdk_metadata() (
  # Each attempt gets a private, disposable pair. Never mix snapshot versions.
  local base dir url sha
  base="$(resolve_sdk_base_url)" || return 1
  log "Resolve OpenWrt $OPENWRT_SDK_VERSION SDK for $OPENWRT_TARGET/$OPENWRT_SUBTARGET"
  dir="$(mktemp -d "$RUNNER_TEMP/openwrt-metadata.XXXXXX")" || return 1
  trap 'rm -rf -- "$dir"' EXIT
  download_checksum_manifest "${base%/}/sha256sums" "$dir/sha256sums" || return 1
  download_http_file "${base%/}/sha256sums.asc" "$dir/sha256sums.asc" || return 1
  verify_openwrt_checksum_manifest "$dir/sha256sums" "$dir/sha256sums.asc" || return 1
  url="$(resolve_sdk_url "$base" "$dir/sha256sums")" || return 1
  sha="$(extract_sdk_checksum "$dir/sha256sums" "${url##*/}" "$base")" || return 1
  printf '%s\t%s\n' "$url" "$sha"
)

download_checksum_manifest() {
  local url="$1" output="$2" remaining=240
  if [[ "$url" == https://downloads.openwrt.org/snapshots/targets/*/sha256sums ]]; then
    if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ]; then
      remaining=$((SDK_DOWNLOAD_DEADLINE - SECONDS))
      [ "$remaining" -gt 0 ] || return 1
      [ "$remaining" -le 240 ] || remaining=240
    fi
    # Full snapshots can exceed 10 MB. Never share an unsigned partial manifest
    # with a later resolution or let it reach the signature check.
    if python3 "$SDK_RANGES" "$url" "$output.ranges" "$remaining" 60 6 1048576; then
      mv "$output.ranges" "$output"
      return
    fi
    rm -f "$output.ranges"
  fi
  download_http_file "$url" "$output"
}

prepare_sdk_metadata() {
  local attempt
  local retry_count=1
  local retry_delay

  if is_true "$SDK_METADATA_REFRESH" && [ -z "$SDK_URL" ]; then
    validate_sdk_metadata_retry_count
    retry_count="$SDK_METADATA_RETRY_COUNT"
  fi

  for ((attempt = 1; attempt <= retry_count; attempt++)); do
    if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ] && [ "$SECONDS" -ge "$SDK_DOWNLOAD_DEADLINE" ]; then
      log "Signed SDK metadata refresh stopped at the download deadline"
      return 1
    fi
    if prepare_sdk_metadata_once; then
      return 0
    fi
    if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ] && [ "$SECONDS" -ge "$SDK_DOWNLOAD_DEADLINE" ]; then
      log "Signed SDK metadata refresh stopped at the download deadline"
      return 1
    fi

    if [ "$attempt" -lt "$retry_count" ]; then
      log "Signed SDK metadata was inconsistent or unavailable; retry resolution (attempt $((attempt + 1))/$retry_count)"
      retry_delay=2
      if [ -n "${SDK_DOWNLOAD_DEADLINE:-}" ]; then
        retry_delay=$((SDK_DOWNLOAD_DEADLINE - SECONDS))
        [ "$retry_delay" -gt 0 ] || return 1
        [ "$retry_delay" -le 2 ] || retry_delay=2
      fi
      sleep "$retry_delay"
    fi
  done

  die "Unable to resolve and verify SDK metadata after $retry_count attempt(s)"
}

prepare_sdk_metadata_once() {
  local archive_name
  local expected_sha256
  local resolved_url

  local metadata
  if [ -n "$SDK_URL" ]; then
    [ -n "$SDK_SHA256" ] || die "SDK_SHA256 is required when SDK_URL is explicitly supplied"
    resolved_url="$SDK_URL"
    expected_sha256="$SDK_SHA256"
  else
    metadata="$(resolve_signed_sdk_metadata)" || return 1
    IFS=$'\t' read -r resolved_url expected_sha256 <<< "$metadata"
    if [ -n "$SDK_SHA256" ] && [ "${SDK_SHA256,,}" != "$expected_sha256" ]; then
      die "Pinned SDK checksum differs from the signed metadata"
    fi
  fi

  if ! expected_sha256="$(normalize_sha256 "$expected_sha256")"; then
    return 1
  fi
  if ! archive_name="$(sdk_archive_name "$resolved_url")"; then
    return 1
  fi

  RESOLVED_SDK_URL="$resolved_url"
  EXPECTED_SDK_SHA256="$expected_sha256"
  SDK_ARCHIVE="$SDK_CACHE_DIR/${expected_sha256}-${archive_name}"
}

emit_sdk_metadata() {
  [ -n "${GITHUB_OUTPUT:-}" ] ||
    die "GITHUB_OUTPUT is required when SDK_METADATA_ONLY=true"

  {
    echo "url=$RESOLVED_SDK_URL"
    echo "sha256=$EXPECTED_SDK_SHA256"
    echo "archive=$SDK_ARCHIVE"
  } >> "$GITHUB_OUTPUT"
}

verify_sdk_checksum() {
  local actual_checksum
  local archive="${1:-$SDK_ARCHIVE}"

  [ -f "$archive" ] || return 1
  actual_checksum="$(sha256sum "$archive" | awk '{print tolower($1)}')"
  [ "$actual_checksum" = "$EXPECTED_SDK_SHA256" ]
}

validate_sdk_download_limits() {
  local setting

  for setting in SDK_DOWNLOAD_TIMEOUT SDK_DOWNLOAD_REQUEST_TIMEOUT SDK_DOWNLOAD_RETRY_COUNT; do
    [[ "${!setting}" =~ ^[1-9][0-9]*$ ]] || die "$setting must be a positive integer: ${!setting}"
  done
}

download_sdk_archive() {
  local url="$1"
  local partial="$2"
  local deadline
  local attempt
  local exit_code=1
  local http_code
  local offset
  local remaining
  local request_timeout

  validate_sdk_download_limits
  deadline="${SDK_DOWNLOAD_DEADLINE:-$((SECONDS + SDK_DOWNLOAD_TIMEOUT))}"
  if [[ "$url" == https://downloads.openwrt.org/snapshots/targets/*/openwrt-sdk-*.tar.* ]]; then
    remaining=$((deadline - SECONDS))
    [ "$remaining" -gt 0 ] || return 1
    # Keep the existing HTTP/1.1 resume fallback and the overall time budget.
    # Only download_sdk may promote the checkpoint after verifying its digest.
    request_timeout="$SDK_DOWNLOAD_REQUEST_TIMEOUT"
    [ "$request_timeout" -le 180 ] || request_timeout=180
    if python3 "$SDK_RANGES" "$url" "$partial" "$remaining" \
      "$request_timeout" "$SDK_DOWNLOAD_RETRY_COUNT" 4194304; then
      return 0
    fi
  fi
  for ((attempt = 1; attempt <= SDK_DOWNLOAD_RETRY_COUNT; attempt++)); do
    remaining=$((deadline - SECONDS))
    if [ "$remaining" -le 0 ]; then
      log "SDK download time budget exhausted; keeping incomplete archive for verified resumption"
      return 1
    fi
    request_timeout="$SDK_DOWNLOAD_REQUEST_TIMEOUT"
    [ "$request_timeout" -le "$remaining" ] || request_timeout="$remaining"
    offset=0
    [ ! -f "$partial" ] || offset="$(wc -c < "$partial")"
    log "SDK transfer $attempt/$SDK_DOWNLOAD_RETRY_COUNT: resume at $offset bytes; ${remaining}s remaining"

    # Recompute -C on every invocation. curl's internal retries can reset the
    # output to the original offset and discard progress from later transfers.
    if http_code="$(curl -fLsS --http1.1 \
      --continue-at - \
      --connect-timeout 20 \
      --max-time "$request_timeout" \
      --speed-limit 1024 \
      --speed-time 60 \
      --write-out '%{http_code}' \
      "$url" -o "$partial")"; then
      # curl can report success for HTTP 416 when using -C. Verify that the
      # checkpoint is actually complete before treating that response as done.
      [ "$http_code" = 416 ] || return 0
      exit_code=0
    else
      exit_code=$?
    fi

    # A complete checkpoint may receive HTTP 416, or a connection can close
    # after the last byte. The trusted hash remains the authority in both cases.
    if verify_sdk_checksum "$partial"; then
      return 0
    fi
    if [ "$exit_code" -eq 33 ] || [ "$http_code" = 416 ]; then
      log "Server did not accept SDK resumption; restart with an empty archive"
      rm -f "$partial"
    fi
    log "SDK transfer incomplete (curl exit $exit_code, HTTP ${http_code:-unknown}); retain progress for retry"
    if [ "$attempt" -lt "$SDK_DOWNLOAD_RETRY_COUNT" ] && [ "$((deadline - SECONDS))" -gt 0 ]; then
      remaining=$((deadline - SECONDS))
      if [ "$remaining" -gt 2 ]; then
        sleep 2
      else
        sleep "$remaining"
      fi
    fi
  done
  [ "$exit_code" -ne 0 ] || exit_code=1
  return "$exit_code"
}

download_sdk() {
  local actual_checksum
  local resolved_url="$1"
  local temporary_archive="${SDK_ARCHIVE}.part"

  mkdir -p "$SDK_CACHE_DIR" || return 1
  if verify_sdk_checksum; then
    log "Use cached, verified SDK archive: $SDK_ARCHIVE"
    return
  fi

  if [ -e "$SDK_ARCHIVE" ]; then
    log "Discard cached SDK archive with invalid SHA-256: $SDK_ARCHIVE"
    rm -f "$SDK_ARCHIVE"
  fi
  case "$resolved_url" in
    file://*)
      if ! cp "${resolved_url#file://}" "$temporary_archive"; then
        rm -f "$temporary_archive"
        return 1
      fi
      ;;
    /*)
      if ! cp "$resolved_url" "$temporary_archive"; then
        rm -f "$temporary_archive"
        return 1
      fi
      ;;
    *)
      if ! verify_sdk_checksum "$temporary_archive" && ! download_sdk_archive "$resolved_url" "$temporary_archive"; then
        return 1
      fi
      ;;
  esac

  actual_checksum="$(sha256sum "$temporary_archive" 2>/dev/null | awk '{print tolower($1)}')" || {
    rm -f "$temporary_archive"
    return 1
  }
  if [ "$actual_checksum" != "$EXPECTED_SDK_SHA256" ]; then
    rm -f "$temporary_archive"
    log "SDK SHA-256 did not match the verified manifest: $resolved_url"
    return 1
  fi
  if ! mv "$temporary_archive" "$SDK_ARCHIVE"; then
    rm -f "$temporary_archive"
    return 1
  fi
  log "Verified SDK SHA-256: $EXPECTED_SDK_SHA256"
}

download_sdk_with_metadata_retry() {
  local attempt
  local previous_archive
  local SDK_DOWNLOAD_DEADLINE

  validate_sdk_metadata_retry_count
  validate_sdk_download_limits
  SDK_DOWNLOAD_DEADLINE=$((SECONDS + SDK_DOWNLOAD_TIMEOUT))

  for ((attempt = 1; attempt <= SDK_METADATA_RETRY_COUNT; attempt++)); do
    if download_sdk "$RESOLVED_SDK_URL"; then
      return 0
    fi

    if ! is_true "$SDK_METADATA_REFRESH" || [ "$attempt" -eq "$SDK_METADATA_RETRY_COUNT" ] ||
      [ "$SECONDS" -ge "$SDK_DOWNLOAD_DEADLINE" ]; then
      break
    fi

    log "SDK download or verification failed; re-resolve signed metadata (attempt $((attempt + 1))/$SDK_METADATA_RETRY_COUNT)"
    SDK_URL=""
    SDK_SHA256=""
    previous_archive="$SDK_ARCHIVE"
    prepare_sdk_metadata || break
    if [ "$previous_archive" != "$SDK_ARCHIVE" ]; then
      rm -f "${previous_archive}.part"
      log "Signed SDK metadata changed; discarded the previous incomplete archive"
    fi
  done

  die "Unable to download an SDK matching verified metadata after $attempt attempt(s)"
}

validate_sdk_metadata_retry_count() {
  [[ "$SDK_METADATA_RETRY_COUNT" =~ ^[1-9][0-9]*$ ]] ||
    die "SDK_METADATA_RETRY_COUNT must be a positive integer: $SDK_METADATA_RETRY_COUNT"
}

extract_sdk() {
  local resolved_url="$1"
  local archive_name
  archive_name="${resolved_url%%\?*}"

  mkdir -p "$SDK_ROOT"
  case "$archive_name" in
    *.tar.zst | *.tzst)
      tar --zstd -xf "$SDK_ARCHIVE" --strip-components=1 -C "$SDK_ROOT"
      ;;
    *.tar.xz | *.txz)
      tar -xJf "$SDK_ARCHIVE" --strip-components=1 -C "$SDK_ROOT"
      ;;
    *.tar.gz | *.tgz)
      tar -xzf "$SDK_ARCHIVE" --strip-components=1 -C "$SDK_ROOT"
      ;;
    *)
      tar -xf "$SDK_ARCHIVE" --strip-components=1 -C "$SDK_ROOT"
      ;;
  esac
}

record_source_revision() {
  local commit="$4"
  local name="$1"
  local ref="$3"
  local repourl="$2"

  printf '%s\t%s\t%s\t%s\n' "$name" "$repourl" "$ref" "$commit" >> "$SOURCE_REVISIONS_FILE"
}

record_git_checkout() {
  local checkout_path="$4"
  local commit

  commit="$(git -C "$checkout_path" rev-parse HEAD)"
  record_source_revision "$1" "$2" "$3" "$commit"
}

record_feed_revisions() {
  local feed_dir
  local feed_name
  local feed_ref
  local feed_url

  for feed_dir in "$SDK_ROOT"/feeds/*; do
    [ -d "$feed_dir/.git" ] || continue
    feed_name="$(basename "$feed_dir")"
    feed_url="$(git -C "$feed_dir" remote get-url origin 2>/dev/null || printf 'unknown')"
    feed_ref="$(git -C "$feed_dir" symbolic-ref --quiet --short HEAD 2>/dev/null || printf 'detached')"
    record_git_checkout "feed-$feed_name" "$feed_url" "$feed_ref" "$feed_dir"
  done
}

git_sparse_clone() {
  local branch="$1"
  local repourl="$2"
  local target_root="$3"
  local repodir
  local sparse_path
  shift 3

  repodir="$SPARSE_ROOT/$(basename "${repourl%.git}")-${branch//\//-}"
  clone_with_retry "$repodir" "$repourl" "$branch" "$@" || return 1
  record_git_checkout "$(basename "${repourl%.git}")-$branch" "$repourl" "$branch" "$repodir"

  for sparse_path in "$@"; do
    local source_path="$repodir/$sparse_path"
    local target_path

    target_path="$SDK_ROOT/$target_root/$sparse_path"

    [ -d "$source_path" ] || die "Sparse package directory not found: $source_path"
    if [ ! -f "$source_path/Makefile" ] &&
      [ -z "$(find "$source_path" -mindepth 2 -maxdepth 2 -type f -name Makefile -print -quit)" ]; then
      die "Package Makefile not found under: $source_path"
    fi

    rm -rf "$target_path"
    mkdir -p "$(dirname "$target_path")"
    cp -a "$source_path" "$target_path"
  done

  rm -rf "$repodir"
}

git_clone_package_repo() {
  local repourl="$1"
  local ref="$2"
  local target_path="$3"
  local makefile_path
  shift 3

  clone_with_retry "$target_path" "$repourl" "$ref" || return 1
  record_git_checkout "$(basename "${repourl%.git}")" "$repourl" "$ref" "$target_path"

  for makefile_path in "$@"; do
    [ -f "$target_path/$makefile_path" ] || die "Package Makefile not found: $target_path/$makefile_path"
  done
}

remove_builtin_packages() {
  # Golang is shared by package builds, so refresh it for every selection.
  rm -rf "$SDK_ROOT/feeds/packages/lang/golang"

  if selection_in frp luci-app-frpc luci-app-frps; then
    rm -rf \
      "$SDK_ROOT/feeds/packages/net/frp" \
      "$SDK_ROOT/feeds/luci/applications/luci-app-frpc" \
      "$SDK_ROOT/feeds/luci/applications/luci-app-frps"
  fi

  selection_in nginx && rm -rf "$SDK_ROOT/feeds/packages/net/nginx"

  if selection_in luci-theme-argon && ! artifact_group_should_be_skipped luci-theme-argon; then
    rm -rf \
      "$SDK_ROOT/feeds/luci/applications/luci-app-argon-config" \
      "$SDK_ROOT/feeds/luci/themes/luci-theme-argon"
  fi
}

load_custom_packages() {
  mkdir -p "$SPARSE_ROOT"

  git_sparse_clone "$GOLANG_REF" "$PACKAGES_REPO" feeds/packages lang/golang

  if selection_in frp luci-app-frpc luci-app-frps; then
    git_sparse_clone "$FRP_REF" "$PACKAGES_REPO" feeds/packages net/frp
    git_sparse_clone "$FRP_LUCI_REF" "$LUCI_REPO" feeds/luci \
      applications/luci-app-frpc \
      applications/luci-app-frps
  fi

  selection_in nginx && git_sparse_clone "$NGINX_REF" "$PACKAGES_REPO" feeds/packages net/nginx

  if selection_in luci-app-gecoosac; then
    git_clone_package_repo "$GECOOSAC_REPO" "$GECOOSAC_REF" "$SDK_ROOT/package/luci-app-gecoosac" \
      gecoosac/Makefile \
      luci-app-gecoosac/Makefile
  fi

  if selection_in luci-theme-argon && ! artifact_group_should_be_skipped luci-theme-argon; then
    git_clone_package_repo "$ARGON_REPO" "$ARGON_REF" "$SDK_ROOT/package/luci-theme-argon" Makefile
    git_clone_package_repo "$ARGON_CONFIG_REPO" "$ARGON_CONFIG_REF" "$SDK_ROOT/package/luci-app-argon-config" Makefile
  fi

  if selection_in luci-theme-aurora && ! artifact_group_should_be_skipped luci-theme-aurora; then
    git_clone_package_repo "$AURORA_REPO" "$AURORA_REF" "$SDK_ROOT/package/luci-theme-aurora" Makefile
    git_clone_package_repo "$AURORA_CONFIG_REPO" "$AURORA_CONFIG_REF" "$SDK_ROOT/package/luci-app-aurora-config" Makefile
  fi

  if selection_in luci-app-openlist2; then
    git_clone_package_repo "$OPENLIST2_REPO" "$OPENLIST2_REF" "$SDK_ROOT/package/openlist2" \
      openlist2/Makefile \
      luci-app-openlist2/Makefile
  fi

  if selection_in luci-app-lucky; then
    git_clone_package_repo "$LUCKY_REPO" "$LUCKY_REF" "$SDK_ROOT/package/lucky" \
      lucky/Makefile \
      luci-app-lucky/Makefile
  fi
}

prune_luci_translations() {
  local lang_dir
  local lang_name
  local po_dir
  local removed_count=0
  local root_dir

  for root_dir in \
    "$SDK_ROOT/package/luci-app-gecoosac" \
    "$SDK_ROOT/package/luci-app-argon-config" \
    "$SDK_ROOT/package/luci-theme-argon" \
    "$SDK_ROOT/package/luci-app-aurora-config" \
    "$SDK_ROOT/package/luci-theme-aurora" \
    "$SDK_ROOT/package/roc" \
    "$SDK_ROOT/package/feeds/luci" \
    "$SDK_ROOT/feeds/luci/applications"; do
    [ -d "$root_dir" ] || continue

    while IFS= read -r -d '' po_dir; do
      while IFS= read -r -d '' lang_dir; do
        lang_name="$(basename "$lang_dir")"
        case "$lang_name" in
          templates | zh_Hans | zh_Hant)
            ;;
          *)
            rm -rf "$lang_dir"
            removed_count=$((removed_count + 1))
            ;;
        esac
      done < <(find "$po_dir" -mindepth 1 -maxdepth 1 -type d -print0)
    done < <(find "$root_dir" -type d -name po -print0)
  done

  log "Pruned LuCI translations: kept zh_Hans and zh_Hant, removed $removed_count other language directories"
}

normalize_config_files() {
  printf '%s\n' "$PACKAGE_CONFIG_FILES" |
    sed -e 's/\r$//' -e 's/#.*$//' |
    tr ',[:space:]' '\n' |
    sed -e '/^$/d'
}

load_config_files() {
  local config_file
  local config_sha256
  local source_file

  : > "$SDK_ROOT/.config"
  : > "$CONFIG_REVISIONS_FILE"
  load_inline_target_profile "$OPENWRT_TARGET_PROFILE"
  mapfile -t CONFIG_FILE_LIST < <(normalize_config_files)

  [ "${#CONFIG_FILE_LIST[@]}" -gt 0 ] || die "PACKAGE_CONFIG_FILES did not contain any config file"

  for config_file in "${CONFIG_FILE_LIST[@]}"; do
    if [ -f "$config_file" ]; then
      source_file="$config_file"
    else
      source_file="$WORKSPACE/$config_file"
    fi

    [ -f "$source_file" ] || die "Config file not found: $config_file"
    config_sha256="$(sha256sum "$source_file" | awk '{print tolower($1)}')"
    printf '%s\t%s\n' "$config_file" "$config_sha256" >> "$CONFIG_REVISIONS_FILE"
    cat "$source_file" >> "$SDK_ROOT/.config"
    printf '\n' >> "$SDK_ROOT/.config"
  done
  cp "$SDK_ROOT/.config" "$REQUESTED_CONFIG"
}

artifact_group_should_be_skipped() {
  [[ "$1" == luci-theme-* && "$PACKAGE_SELECTED_ARCH" == ALL && "$PACKAGE_ARCH_NAME" != x86-64 ]]
}

generate_compile_targets() {
  local targets
  targets="$(python3 "$SDK_PACKAGES" plan "$PACKAGE_SELECTION" "$PACKAGE_ARCH_NAME" \
    "$PACKAGE_SELECTED_ARCH" "$REQUESTED_CONFIG" "$SDK_ROOT/.config" "$PACKAGE_PLAN")" || return 1
  mapfile -t COMPILE_TARGETS <<< "$targets"
}

compile_packages() {
  local compile_target start
  local final_exit_code
  local job_count
  local parallel_exit_code
  local result

  : > "$COMPILE_RESULTS_FILE"
  COMPILE_FAILURE_COUNT=0
  job_count="$(nproc)"

  for compile_target in "${COMPILE_TARGETS[@]}"; do
    start=$SECONDS
    result=success
    parallel_exit_code=0
    final_exit_code=0

    if make -j"$job_count" "$compile_target"; then
      :
    else
      parallel_exit_code=$?
      log "Parallel compile failed for $compile_target; retry with a single job and verbose output"
      if make -j1 "$compile_target" V=s; then
        :
      else
        final_exit_code=$?
        result=failed
        COMPILE_FAILURE_COUNT=$((COMPILE_FAILURE_COUNT + 1))
        log "Compile failed for $compile_target (exit code $final_exit_code); continue with remaining targets"
      fi
    fi

    printf '%s\t%s\t%s\t%s\t%s\n' \
      "$compile_target" \
      "$result" \
      "$final_exit_code" \
      "$parallel_exit_code" "$((SECONDS - start))" >> "$COMPILE_RESULTS_FILE"
  done
}

generate_build_info() {
  local effective_config_sha256
  local repository_commit="${GITHUB_SHA:-}"
  local repository_ref="${GITHUB_REF_NAME:-${GITHUB_REF:-unknown}}"
  local repository_url=""

  if [ -n "${GITHUB_REPOSITORY:-}" ]; then
    repository_url="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY}"
  else
    repository_url="$(git -C "$WORKSPACE" remote get-url origin 2>/dev/null || true)"
  fi
  if [ -z "$repository_commit" ]; then
    repository_commit="$(git -C "$WORKSPACE" rev-parse HEAD 2>/dev/null || printf 'unknown')"
  fi
  [ -n "$repository_url" ] || repository_url=unknown
  effective_config_sha256="$(sha256sum "$SDK_ROOT/.config" | awk '{print tolower($1)}')"

  BUILD_INFO_REPOSITORY_URL="$repository_url" \
    BUILD_INFO_REPOSITORY_COMMIT="$repository_commit" \
    BUILD_INFO_REPOSITORY_REF="$repository_ref" \
    BUILD_INFO_SDK_VERSION="$OPENWRT_SDK_VERSION" \
    BUILD_INFO_SDK_TARGET="$OPENWRT_TARGET" \
    BUILD_INFO_SDK_SUBTARGET="$OPENWRT_SUBTARGET" \
    BUILD_INFO_SDK_PROFILE="$OPENWRT_TARGET_PROFILE" \
    BUILD_INFO_SDK_URL="$RESOLVED_SDK_URL" \
    BUILD_INFO_SDK_SHA256="$EXPECTED_SDK_SHA256" \
    BUILD_INFO_SDK_ARCHIVE="$(sdk_archive_name "$RESOLVED_SDK_URL")" \
    BUILD_INFO_PACKAGE_SELECTION="$PACKAGE_SELECTION" \
    BUILD_INFO_PACKAGE_ARCH_NAME="$PACKAGE_ARCH_NAME" \
    BUILD_INFO_PACKAGE_SELECTED_ARCH="$PACKAGE_SELECTED_ARCH" \
    BUILD_INFO_EFFECTIVE_CONFIG_SHA256="$effective_config_sha256" \
    BUILD_INFO_COMPILE_FAILURE_COUNT="$COMPILE_FAILURE_COUNT" \
    python3 - "$BUILD_INFO_FILE" "$SOURCE_REVISIONS_FILE" "$CONFIG_REVISIONS_FILE" "$COMPILE_RESULTS_FILE" <<'PY'
import csv
import datetime
import json
import os
import sys

output_path, sources_path, configs_path, results_path = sys.argv[1:]


def read_tsv(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", newline="") as stream:
        return [row for row in csv.reader(stream, delimiter="\t") if row]


sources = [
    {
        "name": row[0],
        "repository": row[1],
        "ref": row[2],
        "commit": row[3],
    }
    for row in read_tsv(sources_path)
    if len(row) >= 4
]
configs = [
    {
        "path": row[0],
        "sha256": row[1],
    }
    for row in read_tsv(configs_path)
    if len(row) >= 2
]
compile_results = [
    {
        "target": row[0],
        "status": row[1],
        "exit_code": int(row[2]),
        "parallel_exit_code": int(row[3]),
        "retried_serially": int(row[3]) != 0,
        "elapsed_seconds": int(row[4]),
    }
    for row in read_tsv(results_path)
]
failure_count = int(os.environ["BUILD_INFO_COMPILE_FAILURE_COUNT"])
build_info = {
    "schema_version": 2,
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    "status": "partial" if failure_count else "success",
    "repository": {
        "url": os.environ["BUILD_INFO_REPOSITORY_URL"],
        "ref": os.environ["BUILD_INFO_REPOSITORY_REF"],
        "commit": os.environ["BUILD_INFO_REPOSITORY_COMMIT"],
    },
    "sdk": {
        "version": os.environ["BUILD_INFO_SDK_VERSION"],
        "target": os.environ["BUILD_INFO_SDK_TARGET"],
        "subtarget": os.environ["BUILD_INFO_SDK_SUBTARGET"],
        "profile": os.environ["BUILD_INFO_SDK_PROFILE"],
        "url": os.environ["BUILD_INFO_SDK_URL"],
        "sha256": os.environ["BUILD_INFO_SDK_SHA256"],
        "archive": os.environ["BUILD_INFO_SDK_ARCHIVE"],
    },
    "build": {
        "package_selection": os.environ["BUILD_INFO_PACKAGE_SELECTION"],
        "package_arch_name": os.environ["BUILD_INFO_PACKAGE_ARCH_NAME"],
        "package_selected_arch": os.environ["BUILD_INFO_PACKAGE_SELECTED_ARCH"],
        "effective_config_sha256": os.environ["BUILD_INFO_EFFECTIVE_CONFIG_SHA256"],
        "compile_failure_count": failure_count,
        "configs": configs,
        "compile_results": compile_results,
    },
    "sources": sources,
    "github": {
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "workflow": os.environ.get("GITHUB_WORKFLOW"),
    },
}

with open(output_path, "w", encoding="utf-8", newline="\n") as stream:
    json.dump(build_info, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
PY
}

copy_artifacts() {
  ARTIFACT_COLLECTION_FAILED=0
  rm -rf -- "$OUTPUT_DIR"
  mkdir -p "$OUTPUT_DIR"
  if ! python3 "$SDK_PACKAGES" pack "$PACKAGE_PLAN" "$SDK_ROOT/bin/packages" \
    "$BUILD_INFO_FILE" "$OUTPUT_DIR" "$RUNNER_TEMP/package-report.json"; then
    ARTIFACT_COLLECTION_FAILED=1
  fi
}

if [ "${BASH_SOURCE[0]}" != "$0" ]; then
  return 0
fi

PACKAGE_SELECTION="$(normalize_package_selection "$PACKAGE_SELECTION")"
OPENWRT_SDK_VERSION="$(normalize_sdk_version "$OPENWRT_SDK_VERSION")"

mkdir -p "$RUNNER_TEMP" "$SDK_CACHE_DIR"

log "Resolve OpenWrt SDK metadata"
log "Selected package group: $PACKAGE_SELECTION"
log "Selected OpenWrt SDK version: $OPENWRT_SDK_VERSION"
prepare_sdk_metadata

if is_true "${SDK_METADATA_ONLY:-false}"; then
  emit_sdk_metadata
  log "Resolved SDK metadata: $RESOLVED_SDK_URL ($EXPECTED_SDK_SHA256)"
  exit 0
fi

log "Download and verify OpenWrt SDK"
download_sdk_with_metadata_retry
if [ -n "${GITHUB_OUTPUT:-}" ]; then
  emit_sdk_metadata
fi
rm -rf "$SDK_ROOT"
extract_sdk "$RESOLVED_SDK_URL"
[ -x "$SDK_ROOT/scripts/feeds" ] || die "Invalid SDK archive: scripts/feeds was not found"
[ -f "$SDK_ROOT/Makefile" ] || die "Invalid SDK archive: Makefile was not found"
: > "$SOURCE_REVISIONS_FILE"

log "Update SDK feeds"
cd "$SDK_ROOT"
update_feeds_with_retry
record_feed_revisions

log "Load custom packages"
remove_builtin_packages
load_custom_packages

log "Refresh SDK feed indexes"
./scripts/feeds update -i -a

log "Install SDK feeds"
./scripts/feeds install -a
prune_luci_translations

log "Load package config"
load_config_files
make defconfig
generate_compile_targets

log "Compile packages"
compile_packages

log "Generate build traceability metadata"
generate_build_info

log "Collect package artifacts"
copy_artifacts

if [ "$COMPILE_FAILURE_COUNT" -gt 0 ] || [ "$ARTIFACT_COLLECTION_FAILED" -ne 0 ]; then
  die "SDK compile or validation failed. Only complete groups were collected. See package-report.json."
fi

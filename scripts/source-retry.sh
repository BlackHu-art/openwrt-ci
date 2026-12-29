#!/usr/bin/env bash

GIT_CLONE_RETRY_COUNT="${GIT_CLONE_RETRY_COUNT:-3}"
if ! [[ "$GIT_CLONE_RETRY_COUNT" =~ ^[1-9][0-9]*$ ]]; then
  echo "Error: GIT_CLONE_RETRY_COUNT must be a positive integer" >&2
  exit 1
fi

# Only use for disposable checkout directories owned by this build.
retry_source_download() {
  local destination="$1" attempt
  shift

  for ((attempt = 1; attempt <= GIT_CLONE_RETRY_COUNT; attempt++)); do
    if "$@"; then
      return 0
    fi
    rm -rf -- "$destination" || return 1
    if [ "$attempt" -lt "$GIT_CLONE_RETRY_COUNT" ]; then
      echo "Download of $destination failed; retrying ($((attempt + 1))/$GIT_CLONE_RETRY_COUNT)" >&2
      sleep $((attempt * 2))
    fi
  done

  echo "Error: download of $destination failed after $GIT_CLONE_RETRY_COUNT attempts" >&2
  return 1
}

clone_source() {
  local destination="$1" url="$2" branch="$3" locked=""
  local options=(--depth=1 --no-tags --branch "$branch" --single-branch)
  shift 3
  if [ -n "${OPENWRT_SOURCE_LOCK:-}" ]; then
    locked="$(python3 "$OPENWRT_SOURCE_LOCK" "${SOURCE_KIND:-plugins}" "$url" "$branch")" || return 1
    options+=(--no-checkout)
  fi
  if [ "$#" -gt 0 ]; then
    options+=(--filter=blob:none --sparse)
  fi
  git clone "${options[@]}" "$url" "$destination" || return 1
  if [ -n "$locked" ]; then
    if [ "$(git -C "$destination" rev-parse HEAD)" != "$locked" ]; then
      git -C "$destination" fetch --no-tags --depth=1 origin "$locked" || return 1
    fi
    git -C "$destination" checkout -B "$branch" "$locked" || return 1
    [ "$(git -C "$destination" rev-parse HEAD)" = "$locked" ] || return 1
  fi
  # With blob filtering, checkout itself can require another network fetch.
  if [ "$#" -gt 0 ]; then
    (cd "$destination" && git sparse-checkout set "$@")
  fi
}

clone_with_retry() {
  rm -rf -- "$1" || return 1
  retry_source_download "$1" clone_source "$@"
}

update_feeds_with_retry() {
  # Never delete existing feeds. A fresh build must discard partial clones
  # because scripts/feeds skips pinned commits if .git already exists.
  if [ -e feeds ] || [ -L feeds ]; then
    ./scripts/feeds update -a
  else
    retry_source_download feeds ./scripts/feeds update -a
  fi
}

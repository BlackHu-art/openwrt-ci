#!/usr/bin/env bash
set -Eeuo pipefail

# Run in bin/targets/<board>/<subtarget> after applying the release filenames.
requested="${1:?missing device config}"
prefix="${2:?missing artifact prefix}"
image_prefix="${3:?missing image prefix}"
expected_kernel="${4:?missing expected kernel}"
actual_kernel="$(awk '$1 == "kernel" && $2 == "-" {print $3; exit}' "$prefix.manifest")"
case "$actual_kernel" in
  "$expected_kernel" | "$expected_kernel"~* | "$expected_kernel"-*) ;;
  *)
    echo "::error::Expected kernel $expected_kernel, found ${actual_kernel:-none} in $prefix.manifest" >&2
    exit 1
    ;;
esac

if grep -Fxq 'CONFIG_TARGET_x86_64_DEVICE_generic=y' "$requested"; then
  for disk in "$image_prefix"-*-combined{,-efi}.img{,.gz}; do
    if [ -s "$disk" ]; then
      printf 'Verified x86 disk %s and kernel %s\n' "$disk" "$expected_kernel"
      exit 0
    fi
  done
  echo "::error::No non-empty combined disk image for $image_prefix" >&2
  exit 1
fi

count=0
failed=0
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  [[ "$line" == CONFIG_TARGET_DEVICE_qualcommax_*_DEVICE_*=y ]] || continue
  profile="${line##*_DEVICE_}"
  profile="${profile%=y}"
  image="$image_prefix-$profile-squashfs-sysupgrade.bin"
  if ! grep -Fxq "$line" "$prefix.config"; then
    echo "::error::$profile was dropped by make defconfig" >&2
    failed=1
  elif [ ! -s "$image" ]; then
    echo "::error::Missing or empty $image. Check the image size warnings." >&2
    failed=1
  fi
  count=$((count + 1))
done < "$requested"
if [ "$count" -eq 0 ]; then
  echo "::error::No supported firmware targets in $requested" >&2
  exit 1
fi
[ "$failed" -eq 0 ] || exit 1
printf 'Verified %d upgrade images for %s and kernel %s\n' "$count" "$prefix" "$expected_kernel"

#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"

check() {
  bash "$root/scripts/check-firmware.sh" requested.config sample "$1" "$2"
}
reject() {
  if check "$1" "$2" > error.log 2>&1; then
    printf 'Unexpected validation success for %s\n' "$3" >&2
    exit 1
  fi
  grep -Fq "$3" error.log || { cat error.log >&2; exit 1; }
}

target=CONFIG_TARGET_DEVICE_qualcommax_ipq60xx_DEVICE
printf '%s\n' "${target}_router=y" "${target}_router-pro=y" > requested.config
cp requested.config sample.config
printf '%s\n' 'kernel - 6.18.68~abcdef-r1' > sample.manifest
printf 'metadata\n' > sample.Packages.tar.gz
prefix=immortalwrt-nowifi-ipq60xx
reject "$prefix" 6.18.68 router-squashfs
printf 'image\n' > "$prefix-router-pro-squashfs-sysupgrade.bin"
printf 'other variant\n' > immortalwrt-qualcommax-ipq60xx-router-squashfs-sysupgrade.bin
touch "$prefix-router-squashfs-sysupgrade.bin"
reject "$prefix" 6.18.68 router-squashfs
printf 'image\n' > "$prefix-router-squashfs-sysupgrade.bin"
check "$prefix" 6.18.68
reject "$prefix" 6.12.122 6.12.122
printf '%s\n' "${target}_router=y" > sample.config
reject "$prefix" 6.18.68 router-pro

printf 'CONFIG_TARGET_x86_64_DEVICE_generic=y\n' > requested.config
cp requested.config sample.config
printf 'kernel - 6.12.122~abcdef-r1\n' > sample.manifest
prefix=immortalwrt-x86-64-generic
printf 'kernel\n' > "$prefix-kernel.bin"
reject "$prefix" 6.12.122 combined
printf 'disk\n' > "$prefix-squashfs-combined-efi.img.gz"
check "$prefix" 6.12.122

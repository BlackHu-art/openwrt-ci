#!/usr/bin/env bash
# Test the SDK build and collection path with only the compiler replaced.
set -Eeuo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
export GITHUB_WORKSPACE="$repo" RUNNER_TEMP="$root" SDK_ROOT="$root/sdk"
export OUTPUT_DIR="$root/output" PACKAGE_ARCH_NAME=x86-64 PACKAGE_SELECTED_ARCH=ALL
export PACKAGE_SELECTION=frp OPENWRT_SDK_VERSION=main
export GITHUB_RUN_ID=42 GITHUB_RUN_ATTEMPT=1 GITHUB_SHA=0123456789012345678901234567890123456789
source "$repo/scripts/SDK-script.sh"
RESOLVED_SDK_URL=https://downloads.example.invalid/example.tar.zst
EXPECTED_SDK_SHA256="$(printf '%064d' 1)"
mkdir -p "$SDK_ROOT"
PACKAGE_CONFIG_FILES=configs/Packages.config
load_config_files
failed_target=""
make() {
  if [[ "$2" == "$failed_target" ]]; then return 2; fi
  if [[ "$2" == */frp/compile && "$*" != *V=s* ]]; then return 7; fi
}
collect() {
  generate_compile_targets
  compile_packages
  generate_build_info
  copy_artifacts
}
out="$SDK_ROOT/bin/packages/x86_64/base"
reset_packages() {
  rm -rf "$SDK_ROOT/bin/packages"
  mkdir -p "$out"
  local name
  for name in "$@"; do printf 'package %s\n' "$name" > "$out/$name-1.0-r1.apk"; done
}
reject() {
  if [ "$ARTIFACT_COLLECTION_FAILED" -ne 1 ] || [ -e "$OUTPUT_DIR/main-$1-$2.zip" ]; then
    echo "FAIL published or ignored incomplete $1 ($3)" >&2
    exit 1
  fi
}
reset_packages frpc frps luci-app-frps luci-i18n-frpc-zh-cn
collect
reject luci-app-frpc x86-64 "missing UI even though make succeeded"
test -s "$OUTPUT_DIR/main-luci-app-frps-x86-64.zip"
reset_packages frpc luci-app-frpc frps luci-app-frps
failed_target=package/feeds/luci/luci-app-frpc/compile
collect
reject luci-app-frpc x86-64 "stale file after compile failure"
test -s "$OUTPUT_DIR/main-luci-app-frps-x86-64.zip"
failed_target=package/feeds/packages/frp/compile
collect
reject luci-app-frpc x86-64 "failed shared target"
reject luci-app-frps x86-64 "failed shared target"
failed_target=""
reset_packages frpc luci-app-frpc
collect
reject luci-app-frps x86-64 "entire group missing"
PACKAGE_SELECTION=luci-app-frpc
for part in luci-i18n-frpc-zh-cn luci-app-frpc frpc; do
  reset_packages "$part"
  collect
  reject luci-app-frpc x86-64 "$part only"
done
reset_packages frpc luci-app-frpc
: > "$out/frpc-1.0-r1.apk"
collect
reject luci-app-frpc x86-64 "empty program"
reset_packages frpc luci-app-frpc
collect
test "$ARTIFACT_COLLECTION_FAILED" -eq 0
python3 - "$OUTPUT_DIR/main-luci-app-frpc-x86-64.zip" <<'PY'
import hashlib,json,sys,zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    info=json.loads(z.read("BUILDINFO.json"))
    assert info["status"]=="success"
    assert info["group"]["required"]==["frpc","luci-app-frpc"]
    assert info["group"]["architectures"]==["x86_64"]
    first=info["build"]["compile_results"][0]
    assert first["retried_serially"] and first["parallel_exit_code"]==7
    assert first["exit_code"]==0 and first["elapsed_seconds"]>=0
    assert set(z.namelist())=={"main-frpc-1.0-r1-x86-64.apk","main-luci-app-frpc-1.0-r1-x86-64.apk","BUILDINFO.json","SHA256SUMS"}
    for row in z.read("SHA256SUMS").decode().splitlines():
        digest,name=row.split("  ",1)
        assert hashlib.sha256(z.read(name)).hexdigest()==digest
PY

PACKAGE_SELECTION=nginx
reset_packages nginx-full nginx-ssl-util
collect
test "$ARTIFACT_COLLECTION_FAILED" -eq 0
printf 'CONFIG_PACKAGE_nginx-ssl=m\n' >> "$SDK_ROOT/.config"
collect
reject nginx x86-64 "enabled nginx-ssl missing"
reset_packages nginx-full nginx-ssl
collect
test "$ARTIFACT_COLLECTION_FAILED" -eq 0
PACKAGE_SELECTION=luci-theme-argon
PACKAGE_SELECTED_ARCH=aarch64
PACKAGE_ARCH_NAME=aarch64
reset_packages luci-theme-argon
collect
reject luci-theme-argon all "missing config app"
out="$SDK_ROOT/bin/packages/aarch64_cortex-a53/luci"
OPENWRT_SDK_VERSION=23.05
PACKAGE_SELECTION=luci-app-gecoosac
reset_packages
printf ipk > "$out/gecoosac_2.2-1_aarch64_cortex-a53.ipk"
printf ipk > "$out/luci-app-gecoosac_git-2026_all.ipk"
collect
unzip -p "$OUTPUT_DIR/23.05-luci-app-gecoosac-aarch64.zip" BUILDINFO.json |
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert set(d["group"]["architectures"])=={"aarch64_cortex-a53","all"}'
echo 'PASS complete groups only, optional translations, shared FRP results, variants, architecture and timings'

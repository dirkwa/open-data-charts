#!/usr/bin/env bash
# Builds tile57 (github.com/beetlebugorg/tile57, MIT), the S-101 reader
# odc.publish_check runs the cells through, at a fixed commit into $1.
# The build embeds the IHO S-101 catalogues tile57's submodules name; the
# binary stays on the runner and is never published.
set -euo pipefail

out="$1"
TILE57_COMMIT=90e86ced593fb99a289e9a6d24738678f789bc30 # v0.4.0
ZIG_VERSION=0.16.0
ZIG_SHA256=70e49664a74374b48b51e6f3fdfbf437f6395d42509050588bd49abe52ba3d00

# The repository's generic User-Agent (odc.shom.USER_AGENT) on every request.
USER_AGENT='open-data-charts/0.1 (+https://github.com/dirkwa/open-data-charts)'
export GIT_HTTP_USER_AGENT="$USER_AGENT"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
zig="zig-x86_64-linux-$ZIG_VERSION"
curl -fsSL --retry 3 --user-agent "$USER_AGENT" -o "$work/$zig.tar.xz" "https://ziglang.org/download/$ZIG_VERSION/$zig.tar.xz"
echo "$ZIG_SHA256  $work/$zig.tar.xz" | sha256sum -c -
tar -xJf "$work/$zig.tar.xz" -C "$work"

git init -q "$work/tile57"
git -C "$work/tile57" fetch -q --depth 1 https://github.com/beetlebugorg/tile57 "$TILE57_COMMIT"
git -C "$work/tile57" checkout -q FETCH_HEAD
git -C "$work/tile57" submodule update -q --init --depth 1
(cd "$work/tile57" && "$work/$zig/zig" build -Doptimize=ReleaseFast)
mkdir -p "$(dirname "$out")"
cp "$work/tile57/zig-out/bin/tile57" "$out"
"$out" version

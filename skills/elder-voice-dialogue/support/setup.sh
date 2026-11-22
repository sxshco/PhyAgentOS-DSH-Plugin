#!/bin/sh
# Prepare external, reusable runtime dependencies for an installed skill.
set -eu
umask 077
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
forge_home=${DSH_FORGE_HOME:-${DSH_HOME:-$HOME/.dsh}/forge}
base=${ELDER_VOICE_SUPPORT:-$forge_home/support/elder-voice}
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "需要 Apple Silicon Mac" >&2; exit 1; }
mkdir -p "$base" "$forge_home/support/bin"
if [ ! -d "$base/venv" ]; then uv venv --python 3.12 "$base/venv"; fi
uv pip install --python "$base/venv/bin/python" -r "$root/support/mac-requirements.txt"
if [ ! -d "$base/gateway/.git" ]; then git clone https://github.com/PhyAgentOS/adapter-forge-gateway.git "$base/gateway"; fi
git -C "$base/gateway" checkout --detach 56b459653ed96c10fdf1779ee09747080df9faf8
"$base/venv/bin/python" "$root/support/models.py" mac "$base"
swiftc -O "$root/native/AudioDevice.swift" -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist \
    -Xlinker "$root/native/Info.plist" -o "$base/audio-device.new"
mv "$base/audio-device.new" "$base/audio-device"
if [ ! -e "$forge_home/support/bin/dora1" ]; then ln -s "$base/venv/bin/dora" "$forge_home/support/bin/dora1"; fi
"$base/audio-device" --authorize
"$base/audio-device" --check-converter
"$base/audio-device" --probe

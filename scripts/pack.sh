#!/usr/bin/env bash
set -euo pipefail

root_dir="${1:-/home/zxc/side-project/auto-podcast}"
out_zip="${2:-$root_dir/auto-podcast.zip}"

tmp_dir="/tmp/auto-podcast"

rm -rf "$tmp_dir"
mkdir -p "$tmp_dir"

rsync -a \
  --exclude='shorts' \
  --exclude='transcripts' \
  --exclude='status.md' \
  --exclude='audio' \
  "$root_dir/" "$tmp_dir/"

mkdir -p "$tmp_dir/audio"
if [[ -f "$root_dir/audio/demo-input.m4a" ]]; then
  cp -f "$root_dir/audio/demo-input.m4a" "$tmp_dir/audio/"
fi

rm -f "$out_zip"
(cd /tmp && zip -r "$out_zip" auto-podcast)

echo "Wrote: $out_zip"

#!/usr/bin/env bash
set -euo pipefail

audio_path="${1:-audio/audio3109620161.m4a}"
seconds="${2:-60}"

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
stub_so="$script_dir/libittnotify_stub.so"
if [[ -f "$stub_so" ]]; then
  export LD_PRELOAD="${stub_so}${LD_PRELOAD:+:$LD_PRELOAD}"
fi

if [[ "$seconds" == "-1" ]]; then
  python3 scripts/transcribe_whisper.py "$audio_path" \
    --model large-v3 \
    --language zh
else
  python3 scripts/transcribe_whisper.py "$audio_path" \
    --model large-v3 \
    --language zh \
    --max-seconds "$seconds"
fi

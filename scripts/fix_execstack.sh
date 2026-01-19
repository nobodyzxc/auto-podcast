#!/usr/bin/env bash
set -euo pipefail

target="${1:-/home/zxc/.conda/envs/podcast-whisper/lib/python3.10/site-packages/torch/lib/libtorch_cpu.so}"

if [[ ! -f "$target" ]]; then
  echo "Target not found: $target" >&2
  exit 1
fi

if command -v execstack >/dev/null 2>&1; then
  execstack -c "$target"
  exit 0
fi

if command -v patchelf >/dev/null 2>&1; then
  if patchelf --help 2>&1 | rg -q "gnu-stack"; then
    patchelf --set-gnu-stack noexec "$target"
    exit 0
  fi
fi

if command -v objcopy >/dev/null 2>&1; then
  tmp="$(mktemp)"
  # Remove any existing GNU_STACK note, then add a non-exec one.
  objcopy --remove-section .note.GNU-stack "$target" "$tmp" 2>/dev/null || cp "$target" "$tmp"
  objcopy --add-section .note.GNU-stack=/dev/null \
    --set-section-flags .note.GNU-stack=contents,alloc,load,readonly "$tmp" "$target"
  rm -f "$tmp"
  exit 0
fi

echo "Need 'execstack' or 'objcopy' to clear execstack on $target" >&2
exit 1

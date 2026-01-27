#!/usr/bin/env bash
set -euo pipefail

transcript="${1:-transcripts/audio3109620161.json}"
media="${2:-audio/audio3109620161.m4a}"

bash scripts/shorts_run.sh "$transcript" "$media" \
  --out-dir shorts \
  --short-seconds 60 \
  --top-n 1 \
  --interactive-qa \
  --qa-context-chars 120 \
  --qa-media "$media" \
  --qa-ui tui \
  --qa-auto-play

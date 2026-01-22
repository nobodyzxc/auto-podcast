#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'USAGE' >&2
Usage:
  shorts_run.sh <transcript.json> <media> [options]

Options:
  --out-dir DIR           Output directory for rendered clips (default: shorts)
  --short-seconds N       Target length per short (default: 60)
  --top-n N               Number of clips to render (default: 5)
  --gap-seconds N         Silence gap threshold for segmentation (default: 0.6)
  --ensure-complete MODE  Boundary completion mode: off|soft|strict
  --interactive-qa        Prompt to extend back/forward, trim, or skip each candidate
  --qa-context-chars N    Number of chars to show in prompt (default: 100)
  --qa-media PATH         Media path for QA audio playback
  --qa-auto-play          Auto-play each candidate during QA
  --use-embeddings        Enable embedding-based clustering for topic diversity
  --embed-model MODEL     Embedding model name (default: intfloat/multilingual-e5-small)
  --cluster-k K           Force number of clusters (default: auto)
  --no-embeddings-cache   Disable embedding cache file
  --copy                  Use stream copy for faster rendering (less precise cuts)
  --burn-subs             Burn subtitles into video (requires --transcript)
  --write-subs            Write SRT files per clip (requires --transcript)
  --transcript JSON       Transcript JSON for subtitle burn-in
  --audio-black-video     If input is audio-only, render black video background
  --black-size WxH        Black background size (default: 1280x720)
  --black-fps N           Black background fps (default: 30)

Example:
  shorts_run.sh transcripts/audio3109620161.json audio/audio3109620161.m4a --out-dir shorts --short-seconds 60 --top-n 3
USAGE
  exit 1
fi

transcript="$1"
media="$2"
shift 2

out_dir="shorts"
short_seconds="60"
gap_seconds="0.6"
top_n="5"
ensure_complete=""
interactive_qa=""
qa_context=""
qa_media=""
qa_auto_play=""
qa_ui=""
use_embeddings=""
copy_mode=""
burn_subs=""
write_subs=""
subtitle_json=""
audio_black=""
black_size=""
black_fps=""
embed_model=""
cluster_k=""
no_cache=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --out-dir)
      out_dir="$2"; shift 2 ;;
    --short-seconds)
      short_seconds="$2"; shift 2 ;;
    --gap-seconds)
      gap_seconds="$2"; shift 2 ;;
    --ensure-complete)
      ensure_complete="--ensure-complete $2"; shift 2 ;;
    --interactive-qa)
      interactive_qa="--interactive-qa"; shift 1 ;;
    --qa-context-chars)
      qa_context="--qa-context-chars $2"; shift 2 ;;
    --qa-media)
      qa_media="--qa-media $2"; shift 2 ;;
    --qa-auto-play)
      qa_auto_play="--qa-auto-play"; shift 1 ;;
    --qa-ui)
      qa_ui="--qa-ui $2"; shift 2 ;;
    --top-n)
      top_n="$2"; shift 2 ;;
    --use-embeddings)
      use_embeddings="--use-embeddings"; shift 1 ;;
    --embed-model)
      embed_model="--embed-model $2"; shift 2 ;;
    --cluster-k)
      cluster_k="--cluster-k $2"; shift 2 ;;
    --no-embeddings-cache)
      no_cache="--no-embeddings-cache"; shift 1 ;;
    --copy)
      copy_mode="--copy"; shift 1 ;;
    --burn-subs)
      burn_subs="--burn-subs"; shift 1 ;;
    --write-subs)
      write_subs="--write-subs"; shift 1 ;;
    --transcript)
      subtitle_json="--transcript $2"; shift 2 ;;
    --audio-black-video)
      audio_black="--audio-black-video"; shift 1 ;;
    --black-size)
      black_size="--black-size $2"; shift 2 ;;
    --black-fps)
      black_fps="--black-fps $2"; shift 2 ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1 ;;
  esac
 done

candidates_json="${transcript%.*}_shorts.json"

python3 scripts/shorts_pipeline.py "$transcript" \
  --output "$candidates_json" \
  --short-seconds "$short_seconds" \
  --gap-seconds "$gap_seconds" \
  --top-n "$top_n" \
  $ensure_complete $interactive_qa $qa_context $qa_media $qa_auto_play $qa_ui $use_embeddings $embed_model $cluster_k $no_cache

python3 scripts/render_shorts.py "$candidates_json" "$media" \
  --out-dir "$out_dir" \
  $copy_mode $burn_subs $write_subs $subtitle_json $audio_black $black_size $black_fps

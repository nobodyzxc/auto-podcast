# Shorts Pipeline Blueprint

## Current State
- Transcription: Whisper -> JSON segments
- Candidate selection: `scripts/shorts_pipeline.py`
  - Optional embeddings + cache
  - Story-boundary completion (default: soft)
- Rendering: `scripts/render_shorts.py`
  - Audio-only -> black video
  - Subtitle burn-in or SRT export
- One-step runner: `scripts/shorts_run.sh`
- Edit list export: `scripts/export_editlist.py` (EDL/FCPXML/CSV)

## Near-Term TODO
- Fine-cut pass (TODO)
  - Requires word-level timestamps to reliably remove stutters/fillers/profanity
  - Optional VAD-based pause trimming
- Sentence segmentation improvements for zh/en mixed speech
- TUI-based interactive QA (audio playback + boundary adjustments)
- Topic titles (human-like summaries)
- CapCut/Premiere/FCP import formats validation matrix

## Fine-Cut Scope (Deferred)
- Remove long pauses (>0.6s)
- Remove fillers (zh/en stopwords)
- Remove stutters/repetitions (word-level)
- Optional profanity removal/bleep

## Notes
- Without word-level timestamps, only segment-level cuts are safe.
- Embeddings are optional; fallback still works without them.

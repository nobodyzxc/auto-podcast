# Auto Podcast Shorts Pipeline

This repo currently focuses on local transcription with Whisper. The next step is an automated "shorts" pipeline that can:
- Understand mixed Chinese/English speech
- Auto-detect key topics
- Assemble ~60s highlight clips
- Clean up filler words, pauses, and profanity

Below is the proposed approach, organized into two tracks: semantic/topic extraction and fine-cut cleanup.

## Quick Start

1) Create environment (pick one):

```
bash env-setup-gpu.sh
```

```
bash env-setup-cpu.sh
```

Optional: install Python deps for embeddings/extra tools:

```
pip install -r requirements-whisper.txt
```

Optional: install diarization deps:

```
pip install -r requirements-diarize.txt
```

2) Transcribe demo audio to JSON (smaller model for faster start):

```
python3 scripts/transcribe_whisper.py audio/demo-input.m4a --model small --language zh
```

3) Extract shorts candidates:

```
python3 scripts/shorts_pipeline.py transcripts/demo-input.json --output transcripts/demo-input_shorts.json
```

4) Render shorts audio files:

```
python3 scripts/render_shorts.py transcripts/demo-input_shorts.json audio/demo-input.m4a --out-dir shorts
```

5) Render subtitle video (black background + burned subtitles):

```
python3 scripts/render_shorts.py transcripts/demo-input_shorts.json audio/demo-input.m4a \
  --out-dir shorts \
  --burn-subs \
  --transcript transcripts/demo-input.json \
  --audio-black-video \
  --black-size 1280x720
```

Optional: speaker diarization (requires Hugging Face token):

```
export HUGGINGFACE_TOKEN=your_token_here
python3 scripts/diarize.py audio/demo-input.m4a --out-dir diarization --rttm --json --srt --csv
```

Tag transcript segments with speaker labels (and SRT with speaker prefix):

```
python3 scripts/diarize.py audio/demo-input.m4a --out-dir diarization --transcript transcripts/demo-input.json
```

Annotate an existing SRT with speaker turns:

```
python3 scripts/annotate_srt.py transcripts/1subs.srt diarization/1_turns.csv --output transcripts/1subs_speakers.srt
```

## Goal
- Input: long-form audio/video
- Output: 60s highlight clips with clean pacing and minimal filler/profanity
- Constraints: mixed zh/en speech, fully automated topic discovery

## Track A: Semantic Understanding + Topic Selection

1) Transcription
- Use Whisper to produce segments with timestamps (already in place).
- Keep language hint = zh, but let model hear mixed zh/en.

2) Segmentation
- Split transcript into candidate chunks using sentence boundaries plus silence gaps.
- Target chunk sizes: 5–30s, with minimal overlap.

3) Embeddings + Clustering
- Generate embeddings for each chunk (local model like `bge` or remote like `text-embedding-3-large`).
- Cluster similar chunks to form topic groups.

4) Topic Naming
- For each cluster, generate a short title (LLM summary or TextRank).
- This yields candidate topics for shorts.

5) Scoring and Ranking
- Score chunks by:
  - salience (keyword density, named entities, numbers)
  - emphasis (exclamations, strong sentiment, definitive statements)
  - structure (question→answer, problem→solution)
- Select top candidates across clusters to keep topic diversity.

## Track B: Fine-Cut Cleanup

1) Silence Trimming
- Use word-level timestamps or VAD.
- Remove pauses longer than ~0.6s, keep natural breathing space around edits.

2) Filler Removal
- Detect fillers ("嗯", "啊", "就是", "like", "you know", "so") and short repetitive phrases.
- Remove short filler segments where it does not harm semantics.

3) Profanity Handling
- Detect profane words via keyword list (zh + en).
- Option 1: cut 0.3–1.0s around the word
- Option 2: bleep/mute the word (preserves timing)

4) Output Assembly
- Concatenate selected 60s ranges.
- Apply small crossfades (audio) or short handles to prevent hard cuts.

## Proposed Implementation Plan

Phase 1: Build a shorts candidate generator
- Input: Whisper JSON transcript
- Output: ranked candidates with start/end times + title + score

Phase 2: Add automated fine-cuts
- Remove long pauses and filler words using word timestamps
- Support profanity filters

Phase 3: Render shorts
- Use ffmpeg to cut and combine into final 60s clips
- Optionally add simple subtitles from transcript

## Parameters (for now)
- Language: mixed zh/en
- Shorts length: 60s
- Topic selection: automatic

---

Next step: implement `scripts/shorts_pipeline.py` and define the transcript schema to operate on.

## Current Script

Generate candidates from a Whisper JSON transcript:

```
python3 scripts/shorts_pipeline.py transcripts/audio3109620161.json --output transcripts/audio3109620161_shorts.json
```

Enable embedding-based clustering (requires `sentence-transformers`, `numpy`, `scikit-learn`):

```
python3 scripts/shorts_pipeline.py transcripts/audio3109620161.json \
  --use-embeddings \
  --output transcripts/audio3109620161_shorts.json
```

Install embedding dependencies + cache the default model:

```
bash scripts/setup_embeddings.sh
```

Embedding cache:
- By default, a cache file is written next to the transcript (e.g. `transcripts/audio3109620161.embeddings.json`).
- Disable cache with `--no-embeddings-cache`.

Render shorts with ffmpeg:

```
python3 scripts/render_shorts.py transcripts/audio3109620161_shorts.json audio/audio3109620161.m4a --out-dir shorts
```

Burn subtitles into video (requires video input and transcript JSON):

```
python3 scripts/render_shorts.py transcripts/audio3109620161_shorts.json video/input.mp4 \
  --out-dir shorts \
  --burn-subs \
  --transcript transcripts/audio3109620161.json
```

Audio-only to MP4 with black background + subtitles:

```
python3 scripts/render_shorts.py transcripts/audio3109620161_shorts.json audio/audio3109620161.m4a \
  --out-dir shorts \
  --burn-subs \
  --transcript transcripts/audio3109620161.json \
  --audio-black-video \
  --black-size 1280x720
```

One-step pipeline (generate + render):

```
bash scripts/shorts_run.sh transcripts/audio3109620161.json audio/audio3109620161.m4a --out-dir shorts --short-seconds 60 --top-n 3
```

Export edit list (Premiere/FCP/CapCut fallback, unverified):

```
python3 scripts/export_editlist.py transcripts/audio3109620161_shorts.json --format edl --output shorts/shorts.edl --fps 30
python3 scripts/export_editlist.py transcripts/audio3109620161_shorts.json --format fcpxml --output shorts/shorts.fcpxml --media video/input.mp4 --fps 30
python3 scripts/export_editlist.py transcripts/audio3109620161_shorts.json --format csv --output shorts/shorts.csv
```

CapCut interoperability notes (unverified):
- Possibly supported: `FCPXML` or PR project import (compatibility needs validation)
- If you only need timestamps + subtitles: use `CSV + SRT`

Interactive QA (standalone):

```
python3 scripts/shorts_qa.py transcripts/audio3109620161_shorts.json transcripts/audio3109620161.json \
  --output transcripts/audio3109620161_shorts_qa.json \
  --qa-media audio/audio3109620161.m4a
```

Quick demo with the new TUI (runs the full select→QA→render pipeline):

```
bash scripts/demo-qa-tui.sh
```

Interactive QA notes:
- Default mode launches a curses-based TUI (falls back to the legacy prompt if the terminal does not support it). Force modes via `--qa-ui auto|cli|tui`.
- Shows sentence-level lines with timestamps (think `transcripts/audio3109620161_first60s.txt`), highlights which lines belong to the candidate, and lets you scroll with `j/k` or PageUp/PageDown.
- Cursor (`>`) marks the currently highlighted line, `*` marks lines already in the candidate, and `->` follows the last line you played.
- Controls: `Ctrl+S`/`n` accept, `s` skip, `j/k` scroll, `PgUp/PgDn` page scroll, `space` play/stop the selected line (同一行再按一次即暫停), `Tab`/`Enter`/`x`/`*` toggle inclusion of the hovered line (clip 至少需保留一句), `c` 清空並只保留當前這一句（方便跳剪模式），`b` back-extend, `e` forward-extend, `t` trim tail, `p` play full clip, `h` play head line, `a` play tail line.
- Multi-select (non-contiguous `*`) now feeds into rendering：輸出音檔/影片會依 `selected_ranges` 真正跳剪。

Usage:

```
bash scripts/shorts_run.sh <transcript.json> <media> [--out-dir DIR] [--short-seconds N] [--top-n N] [--gap-seconds N] [--use-embeddings] [--copy]
```

Options:
- `--out-dir DIR`: Output directory for rendered clips (default: `shorts`)
- `--short-seconds N`: Target length per short (default: `60`)
- `--top-n N`: Number of clips to render (default: `5`)
- `--gap-seconds N`: Silence gap threshold for segmentation (default: `0.6`)
- `--ensure-complete MODE`: Boundary completion mode: `off|soft|strict` (default: `off`)
- `--interactive-qa`: Prompt to extend back/forward, trim, or skip each candidate
- `--qa-context-chars N`: Number of chars to show in the prompt (default: `100`)
- `--qa-media PATH`: Media path for QA audio playback (mpv preferred, ffplay fallback)
- `--qa-auto-play`: Auto-play each candidate during QA
- `--qa-ui MODE`: `auto` (default) picks TUI when available, `cli` keeps the legacy prompt, `tui` enforces the curses UI
- `--use-embeddings`: Enable embedding-based clustering for topic diversity
- `--embed-model MODEL`: Embedding model name (default: `intfloat/multilingual-e5-small`)
- `--cluster-k K`: Force number of clusters (default: auto)
- `--no-embeddings-cache`: Disable embedding cache file
- `--copy`: Use stream copy for faster rendering (less precise cuts)
- `--burn-subs`: Burn subtitles into video (requires `--transcript`)
- `--write-subs`: Write SRT files per clip (requires `--transcript`)
- `--transcript JSON`: Transcript JSON for subtitle burn-in
- `--audio-black-video`: If input is audio-only, render black video background
- `--black-size WxH`: Black background size (default: `1280x720`)
- `--black-fps N`: Black background fps (default: `30`)

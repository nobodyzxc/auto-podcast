#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

from shorts_pipeline import build_chunks, interactive_adjust


def main() -> int:
    parser = argparse.ArgumentParser(description="Interactive QA for shorts candidates.")
    parser.add_argument("candidates_json", help="Candidates JSON path")
    parser.add_argument("transcript_json", help="Whisper transcript JSON path")
    parser.add_argument("--output", required=True)
    parser.add_argument("--gap-seconds", type=float, default=0.6)
    parser.add_argument("--short-seconds", type=float, default=60.0)
    parser.add_argument("--qa-context-chars", type=int, default=100)
    parser.add_argument("--qa-media", default=None, help="Media path for QA audio playback")
    parser.add_argument("--qa-auto-play", action="store_true", help="Auto-play each candidate during QA")
    parser.add_argument(
        "--qa-ui",
        choices=["auto", "cli", "tui"],
        default="auto",
        help="UI mode for the QA session",
    )
    args = parser.parse_args()

    candidates_path = Path(args.candidates_json)
    transcript_path = Path(args.transcript_json)

    candidates = json.loads(candidates_path.read_text(encoding="utf-8")).get("candidates") or []
    segments = json.loads(transcript_path.read_text(encoding="utf-8")).get("segments") or []
    if not candidates or not segments:
        raise SystemExit("Missing candidates or segments.")

    chunks = build_chunks(segments, args.gap_seconds)
    updated = interactive_adjust(
        candidates,
        chunks,
        args.short_seconds,
        args.qa_context_chars,
        args.qa_media,
        args.qa_auto_play,
        args.qa_ui,
    )

    out = {"source": str(candidates_path), "candidates": updated}
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

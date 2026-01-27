#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path


def format_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    ms = int(round(seconds * 1000))
    s = ms // 1000
    ms = ms % 1000
    m = s // 60
    s = s % 60
    h = m // 60
    m = m % 60
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def format_srt_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    ms = int(round(seconds * 1000))
    s = ms // 1000
    ms = ms % 1000
    m = s // 60
    s = s % 60
    h = m // 60
    m = m % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_txt(segments, out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8") as f:
        for seg in segments:
            start = format_ts(seg.get("start", 0))
            end = format_ts(seg.get("end", 0))
            text = (seg.get("text") or "").strip()
            f.write(f"[{start} -> {end}] {text}\n")


def write_srt(segments, out_path: Path) -> None:
    lines = []
    idx = 1
    for seg in segments:
        start = format_srt_ts(seg.get("start", 0))
        end = format_srt_ts(seg.get("end", 0))
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")
        idx += 1
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Transcribe audio with local Whisper (timestamped)."
    )
    parser.add_argument("audio", help="Path to audio file")
    parser.add_argument("--model", default="small", help="Whisper model name")
    parser.add_argument("--language", default="zh", help="Language hint, e.g. zh")
    parser.add_argument(
        "--offset-seconds",
        type=float,
        default=0,
        help="Start offset in seconds (default: 0)",
    )
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=None,
        help="Only transcribe this many seconds (for quick tests)",
    )
    parser.add_argument(
        "--output-dir",
        default="transcripts",
        help="Directory for outputs (default: transcripts)",
    )
    parser.add_argument("--srt", action="store_true", help="Also write SRT subtitle file")
    args = parser.parse_args()

    try:
        import whisper
    except Exception:
        print(
            "Missing dependency: openai-whisper. Install with:\n"
            "  pip install -U openai-whisper\n"
            "Also ensure ffmpeg is installed and on PATH.",
            file=sys.stderr,
        )
        return 1

    audio_path = Path(args.audio)
    if not audio_path.exists():
        print(f"Audio not found: {audio_path}", file=sys.stderr)
        return 1

    model = whisper.load_model(args.model)
    audio = whisper.load_audio(str(audio_path))
    if args.offset_seconds or args.max_seconds:
        start = int(max(args.offset_seconds, 0) * 16000)
        end = None
        if args.max_seconds:
            end = start + int(args.max_seconds * 16000)
        audio = audio[start:end]

    result = model.transcribe(
        audio,
        language=args.language,
        task="transcribe",
        fp16=False,
        verbose=False,
    )

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = audio_path.stem
    if args.max_seconds:
        stem = f"{stem}_first{int(args.max_seconds)}s"
    if args.offset_seconds:
        stem = f"{stem}_offset{int(args.offset_seconds)}s"

    json_path = out_dir / f"{stem}.json"
    txt_path = out_dir / f"{stem}.txt"
    srt_path = out_dir / f"{stem}.srt"

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    write_txt(result.get("segments", []), txt_path)
    if args.srt:
        write_srt(result.get("segments", []), srt_path)

    print(f"Wrote: {json_path}")
    print(f"Wrote: {txt_path}")
    if args.srt:
        print(f"Wrote: {srt_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

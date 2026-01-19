#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
from pathlib import Path
from datetime import timedelta


def slugify(text: str) -> str:
    text = re.sub(r"\s+", "_", text.strip())
    text = re.sub(r"[^A-Za-z0-9_\\-\\u4e00-\\u9fff]+", "", text)
    return text[:32] or "clip"


def format_srt_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    ms = int(round(seconds * 1000))
    s = ms // 1000
    ms = ms % 1000
    h = s // 3600
    s = s % 3600
    m = s // 60
    s = s % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(segments, clip_start: float, clip_end: float) -> str:
    lines = []
    idx = 1
    for seg in segments:
        start = float(seg.get("start", 0))
        end = float(seg.get("end", start))
        if end <= clip_start or start >= clip_end:
            continue
        rel_start = max(0.0, start - clip_start)
        rel_end = min(clip_end - clip_start, end - clip_start)
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        lines.append(str(idx))
        lines.append(f"{format_srt_ts(rel_start)} --> {format_srt_ts(rel_end)}")
        lines.append(text)
        lines.append("")
        idx += 1
    return "\n".join(lines)


def run_ffmpeg(
    media_path: Path,
    out_path: Path,
    start: float,
    end: float,
    reencode: bool,
    crf: int,
    preset: str,
    has_video: bool,
    subs_path: Path | None,
    audio_black: bool,
    black_size: str,
    black_fps: int,
):
    duration = max(0.0, end - start)
    cmd = ["ffmpeg", "-y"]
    if audio_black:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={black_size}:r={black_fps}:d={duration:.3f}",
            "-ss",
            f"{start:.3f}",
            "-to",
            f"{end:.3f}",
            "-i",
            str(media_path),
        ]
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        cmd += [
            "-i",
            str(media_path),
            "-ss",
            f"{start:.3f}",
            "-to",
            f"{end:.3f}",
            "-map",
            "0:a:0",
        ]
        if has_video:
            cmd += ["-map", "0:v:0"]
    cmd += ["-avoid_negative_ts", "1"]
    if has_video:
        cmd += ["-map", "0:v:0"]
    if reencode:
        if has_video:
            cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", preset]
        cmd += ["-c:a", "aac"]
    else:
        if has_video:
            cmd += ["-c", "copy"]
        else:
            cmd += ["-c:a", "copy"]
    if subs_path and has_video:
        cmd += ["-vf", f"subtitles={subs_path}"]
    cmd += [str(out_path)]
    subprocess.check_call(cmd)


def detect_has_video(media_path: Path) -> bool:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(media_path),
            ],
            text=True,
        ).strip()
        return bool(out)
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Render shorts from candidate JSON.")
    parser.add_argument("candidates_json", help="Shorts candidates JSON path")
    parser.add_argument("media", help="Source media file (audio or video)")
    parser.add_argument("--out-dir", default="shorts", help="Output directory")
    parser.add_argument("--top-n", type=int, default=None, help="Render top N candidates")
    parser.add_argument("--copy", action="store_true", help="Use stream copy (fast, less accurate)")
    parser.add_argument("--crf", type=int, default=20)
    parser.add_argument("--preset", default="medium")
    parser.add_argument("--transcript", help="Whisper JSON for subtitle burn-in")
    parser.add_argument("--burn-subs", action="store_true", help="Burn subtitles into video")
    parser.add_argument("--write-subs", action="store_true", help="Write SRT files for each clip")
    parser.add_argument(
        "--audio-black-video",
        action="store_true",
        help="If input is audio-only, render with black video background",
    )
    parser.add_argument("--black-size", default="1280x720")
    parser.add_argument("--black-fps", type=int, default=30)
    args = parser.parse_args()

    candidates_path = Path(args.candidates_json)
    media_path = Path(args.media)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    data = json.loads(candidates_path.read_text(encoding="utf-8"))
    candidates = data.get("candidates") or []
    if args.top_n:
        candidates = candidates[: args.top_n]

    has_video = detect_has_video(media_path)
    audio_black = args.audio_black_video and not has_video
    if audio_black:
        has_video = True
    suffix = ".mp4" if has_video else ".m4a"
    transcript_segments = None
    if args.burn_subs or args.write_subs:
        if not args.transcript:
            raise SystemExit("--burn-subs/--write-subs requires --transcript")
        transcript_data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
        transcript_segments = transcript_data.get("segments") or []

    for idx, cand in enumerate(candidates, 1):
        start = float(cand["start"])
        end = float(cand["end"])
        title = slugify(cand.get("title", "clip"))
        out_path = out_dir / f"{idx:02d}_{title}_{start:.2f}-{end:.2f}{suffix}"
        subs_path = None
        if args.write_subs or (args.burn_subs and has_video):
            subs_path = out_dir / f"{idx:02d}_{title}_{start:.2f}-{end:.2f}.srt"
            srt = build_srt(transcript_segments, start, end)
            subs_path.write_text(srt, encoding="utf-8")
        run_ffmpeg(
            media_path,
            out_path,
            start,
            end,
            not args.copy,
            args.crf,
            args.preset,
            has_video,
            subs_path,
            audio_black,
            args.black_size,
            args.black_fps,
        )
        print(f"Wrote: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

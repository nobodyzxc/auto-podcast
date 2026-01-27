#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path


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


def build_srt(segments, ranges) -> str:
    lines = []
    idx = 1
    offset = 0.0
    seg_idx = 0
    n = len(segments)
    for r in ranges:
        r_start = float(r.get("start", 0.0))
        r_end = float(r.get("end", r_start))
        if r_end <= r_start:
            continue
        while seg_idx < n and float(segments[seg_idx].get("end", 0.0)) <= r_start:
            seg_idx += 1
        j = seg_idx
        while j < n:
            seg = segments[j]
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", start))
            if start >= r_end:
                break
            if end <= r_start:
                j += 1
                continue
            rel_start = max(0.0, start - r_start) + offset
            rel_end = max(rel_start, min(r_end - r_start, end - r_start) + offset)
            text = (seg.get("text") or "").strip()
            if text and rel_end > rel_start:
                lines.append(str(idx))
                lines.append(f"{format_srt_ts(rel_start)} --> {format_srt_ts(rel_end)}")
                lines.append(text)
                lines.append("")
                idx += 1
            j += 1
        offset += max(0.0, r_end - r_start)
        seg_idx = j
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


def _run_concat_filter(
    media_path: Path,
    out_path: Path,
    ranges: list[dict],
    include_video: bool,
    crf: int,
    preset: str,
    subs_path: Path | None,
):
    if not ranges:
        raise RuntimeError("No ranges to render")
    filter_parts: list[str] = []
    for idx, r in enumerate(ranges):
        start = max(0.0, float(r.get("start", 0.0)))
        end = max(start, float(r.get("end", start)))
        filter_parts.append(
            f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{idx}]"
        )
        if include_video:
            filter_parts.append(
                f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{idx}]"
            )
    if include_video:
        v_inputs = "".join(f"[v{idx}]" for idx in range(len(ranges)))
        a_inputs = "".join(f"[a{idx}]" for idx in range(len(ranges)))
        filter_parts.append(f"{v_inputs}{a_inputs}concat=n={len(ranges)}:v=1:a=1[vcat][acat]")
        video_label = "[vcat]"
    else:
        a_inputs = "".join(f"[a{idx}]" for idx in range(len(ranges)))
        filter_parts.append(f"{a_inputs}concat=n={len(ranges)}:v=0:a=1[acat]")
        video_label = None
    if include_video and subs_path:
        filter_parts.append(f"{video_label}subtitles={subs_path}[vout]")
        video_label = "[vout]"
    filter_complex = "; ".join(filter_parts)
    cmd = ["ffmpeg", "-y", "-i", str(media_path), "-filter_complex", filter_complex]
    if include_video:
        cmd += [
            "-map",
            video_label,
            "-map",
            "[acat]",
            "-c:v",
            "libx264",
            "-crf",
            str(crf),
            "-preset",
            preset,
            "-c:a",
            "aac",
        ]
    else:
        cmd += ["-map", "[acat]", "-c:a", "aac"]
    cmd.append(str(out_path))
    subprocess.check_call(cmd)


def _attach_black_video(
    audio_path: Path,
    out_path: Path,
    duration: float,
    subs_path: Path | None,
    black_size: str,
    black_fps: int,
    crf: int,
    preset: str,
):
    duration = max(0.0, duration)
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s={black_size}:r={black_fps}:d={duration:.3f}",
        "-i",
        str(audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        preset,
        "-c:a",
        "aac",
    ]
    if subs_path:
        cmd += ["-vf", f"subtitles={subs_path}"]
    cmd.append(str(out_path))
    subprocess.check_call(cmd)


def _clean_ranges(ranges):
    cleaned: list[dict] = []
    for r in ranges or []:
        start = float(r.get("start", 0.0))
        end = float(r.get("end", start))
        if end - start <= 0.0:
            continue
        cleaned.append({"start": start, "end": end})
    return cleaned


def _render_multi_range(
    media_path: Path,
    out_path: Path,
    ranges: list[dict],
    source_has_video: bool,
    crf: int,
    preset: str,
    subs_path: Path | None,
    audio_black: bool,
    black_size: str,
    black_fps: int,
):
    ranges = _clean_ranges(ranges)
    if not ranges:
        raise RuntimeError("No valid ranges for concat render")
    total_duration = sum(max(0.0, r["end"] - r["start"]) for r in ranges)
    if source_has_video:
        _run_concat_filter(
            media_path,
            out_path,
            ranges,
            include_video=True,
            crf=crf,
            preset=preset,
            subs_path=subs_path,
        )
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_audio = Path(tmpdir) / "audio.m4a"
        _run_concat_filter(
            media_path,
            tmp_audio,
            ranges,
            include_video=False,
            crf=crf,
            preset=preset,
            subs_path=None,
        )
        if audio_black:
            _attach_black_video(
                tmp_audio,
                out_path,
                total_duration,
                subs_path,
                black_size,
                black_fps,
                crf,
                preset,
            )
        else:
            import shutil

            try:
                tmp_audio.replace(out_path)
            except OSError:
                shutil.copy2(tmp_audio, out_path)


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

    source_has_video = detect_has_video(media_path)
    audio_black = args.audio_black_video and not source_has_video
    has_video_output = source_has_video or audio_black
    suffix = ".mp4" if has_video_output else ".m4a"
    transcript_segments = None
    if args.burn_subs or args.write_subs:
        if not args.transcript:
            raise SystemExit("--burn-subs/--write-subs requires --transcript")
        transcript_data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
        transcript_segments = transcript_data.get("segments") or []

    for idx, cand in enumerate(candidates, 1):
        ranges = cand.get("selected_ranges") or []
        if not ranges:
            ranges = [{"start": float(cand.get("start", 0.0)), "end": float(cand.get("end", 0.0))}]
        ranges = _clean_ranges(ranges)
        if not ranges:
            continue
        clip_start = ranges[0]["start"]
        clip_end = ranges[-1]["end"]
        title = slugify(cand.get("title", "clip"))
        out_path = out_dir / f"{idx:02d}_{title}_{clip_start:.2f}-{clip_end:.2f}{suffix}"
        subs_path = None
        if args.write_subs or (args.burn_subs and has_video_output):
            subs_path = out_dir / f"{idx:02d}_{title}_{clip_start:.2f}-{clip_end:.2f}.srt"
            srt = build_srt(transcript_segments, ranges)
            subs_path.write_text(srt, encoding="utf-8")
        if len(ranges) == 1:
            start = ranges[0]["start"]
            end = ranges[0]["end"]
            run_ffmpeg(
                media_path,
                out_path,
                start,
                end,
                not args.copy,
                args.crf,
                args.preset,
                has_video_output,
                subs_path,
                audio_black,
                args.black_size,
                args.black_fps,
            )
        else:
            if args.copy:
                print(
                    f"Clip {idx:02d} uses jump cuts; --copy is ignored to ensure accurate concat.",
                    flush=True,
                )
            _render_multi_range(
                media_path,
                out_path,
                ranges,
                source_has_video,
                args.crf,
                args.preset,
                subs_path if source_has_video else None,
                audio_black,
                args.black_size,
                args.black_fps,
            )
        print(f"Wrote: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

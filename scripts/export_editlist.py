#!/usr/bin/env python3
import argparse
import csv
import json
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree


def timecode_from_seconds(seconds: float, fps: int) -> str:
    total_frames = int(round(seconds * fps))
    frames = total_frames % fps
    total_seconds = total_frames // fps
    s = total_seconds % 60
    m = (total_seconds // 60) % 60
    h = total_seconds // 3600
    return f"{h:02d}:{m:02d}:{s:02d}:{frames:02d}"


def duration_rational(seconds: float, fps: int) -> str:
    total_frames = int(round(seconds * fps))
    return f"{total_frames}/{fps}s"


def write_csv(out_path: Path, candidates: list[dict]):
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["index", "start", "end", "duration", "title"])
        for idx, c in enumerate(candidates, 1):
            start = float(c["start"])
            end = float(c["end"])
            writer.writerow([idx, f"{start:.3f}", f"{end:.3f}", f"{end-start:.3f}", c.get("title", "")])


def write_edl(out_path: Path, candidates: list[dict], fps: int, audio_only: bool):
    lines = ["TITLE: shorts", "FCM: NON-DROP FRAME"]
    track = "A" if audio_only else "V"
    rec_time = 0.0
    for idx, c in enumerate(candidates, 1):
        start = float(c["start"])
        end = float(c["end"])
        duration = max(0.0, end - start)
        src_in = timecode_from_seconds(start, fps)
        src_out = timecode_from_seconds(end, fps)
        rec_in = timecode_from_seconds(rec_time, fps)
        rec_out = timecode_from_seconds(rec_time + duration, fps)
        event = f"{idx:03d}  AX       {track}     C        {src_in} {src_out} {rec_in} {rec_out}"
        name = c.get("title") or f"clip_{idx:02d}"
        lines.append(event)
        lines.append(f"* FROM CLIP NAME: {name}")
        rec_time += duration
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_fcpxml(
    out_path: Path,
    candidates: list[dict],
    media_path: Path,
    fps: int,
    width: int,
    height: int,
    audio_only: bool,
):
    fcpxml = Element("fcpxml", version="1.8")
    resources = SubElement(fcpxml, "resources")
    format_el = SubElement(
        resources,
        "format",
        id="r1",
        name=f"FFVideoFormatRate{fps}",
        frameDuration=f"1/{fps}s",
        width=str(width),
        height=str(height),
        colorSpace="1-1-1",
    )
    media_src = media_path.resolve().as_uri()
    asset_attrs = {
        "id": "r2",
        "name": media_path.name,
        "src": media_src,
        "duration": duration_rational(max(c["end"] for c in candidates), fps),
        "format": "r1",
    }
    if audio_only:
        asset_attrs["hasVideo"] = "0"
        asset_attrs["hasAudio"] = "1"
    SubElement(resources, "asset", **asset_attrs)

    library = SubElement(fcpxml, "library")
    event = SubElement(library, "event", name="shorts")
    project = SubElement(event, "project", name="shorts")
    seq_duration = duration_rational(sum(float(c["end"]) - float(c["start"]) for c in candidates), fps)
    sequence = SubElement(project, "sequence", duration=seq_duration, format="r1")
    spine = SubElement(sequence, "spine")

    offset = 0.0
    for idx, c in enumerate(candidates, 1):
        start = float(c["start"])
        end = float(c["end"])
        duration = max(0.0, end - start)
        SubElement(
            spine,
            "asset-clip",
            name=c.get("title") or f"clip_{idx:02d}",
            offset=duration_rational(offset, fps),
            ref="r2",
            start=duration_rational(start, fps),
            duration=duration_rational(duration, fps),
        )
        offset += duration

    ElementTree(fcpxml).write(out_path, encoding="utf-8", xml_declaration=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export edit list for NLEs.")
    parser.add_argument("candidates_json", help="Shorts candidates JSON path")
    parser.add_argument("--format", choices=["edl", "fcpxml", "csv"], default="edl")
    parser.add_argument("--output", required=True)
    parser.add_argument("--media", help="Media path (required for fcpxml)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--audio-only", action="store_true")
    args = parser.parse_args()

    data = json.loads(Path(args.candidates_json).read_text(encoding="utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        raise SystemExit("No candidates found.")

    out_path = Path(args.output)
    if args.format == "csv":
        write_csv(out_path, candidates)
        return 0
    if args.format == "edl":
        write_edl(out_path, candidates, args.fps, args.audio_only)
        return 0
    if args.format == "fcpxml":
        if not args.media:
            raise SystemExit("--media is required for fcpxml export")
        write_fcpxml(out_path, candidates, Path(args.media), args.fps, args.width, args.height, args.audio_only)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

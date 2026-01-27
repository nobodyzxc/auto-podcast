#!/usr/bin/env python3
import argparse
import csv
import json
import re
from pathlib import Path


def parse_srt_ts(ts: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+),(\d+)", ts.strip())
    if not m:
        return 0.0
    h, mnt, s, ms = map(int, m.groups())
    return h * 3600 + mnt * 60 + s + ms / 1000.0


def format_srt_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    ms = int(round(seconds * 1000))
    s = ms // 1000
    ms = ms % 1000
    m = s // 60
    s = s % 60
    h = m // 60
    m = m % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(text: str) -> list[dict]:
    blocks = re.split(r"\n\s*\n", text.strip())
    entries = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_line = lines[1] if re.search(r"-->", lines[1]) else lines[0]
        if "-->" not in time_line:
            continue
        start_str, end_str = [t.strip() for t in time_line.split("-->")]
        start = parse_srt_ts(start_str)
        end = parse_srt_ts(end_str)
        text_lines = lines[2:] if re.search(r"-->", lines[1]) else lines[1:]
        entries.append({"start": start, "end": end, "text": "\n".join(text_lines)})
    return entries


def load_turns(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "turns" in data:
            return data["turns"]
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "candidates" in data:
            return data["candidates"]
        return data.get("segments", [])
    if path.suffix.lower() == ".csv":
        turns = []
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                turns.append(
                    {
                        "start": float(row["Start_Time"]),
                        "end": float(row["End_Time"]),
                        "speaker": row["Speaker_Label"],
                    }
                )
        return turns
    raise SystemExit(f"Unsupported turns format: {path}")


def overlap(a_start, a_end, b_start, b_end) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def annotate(entries: list[dict], turns: list[dict]) -> list[dict]:
    out = []
    for e in entries:
        best = ("SPEAKER", 0.0)
        for t in turns:
            ov = overlap(e["start"], e["end"], float(t["start"]), float(t["end"]))
            if ov > best[1]:
                best = (t.get("speaker") or "SPEAKER", ov)
        out.append(
            {
                "start": e["start"],
                "end": e["end"],
                "text": f"{best[0]}: {e['text']}",
            }
        )
    return out


def write_srt(entries: list[dict], out_path: Path) -> None:
    lines = []
    idx = 1
    for e in entries:
        lines.append(str(idx))
        lines.append(f"{format_srt_ts(e['start'])} --> {format_srt_ts(e['end'])}")
        lines.append(e["text"])
        lines.append("")
        idx += 1
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Annotate SRT with speaker labels.")
    parser.add_argument("srt", help="Input SRT path")
    parser.add_argument("turns", help="Diarization turns (CSV or JSON)")
    parser.add_argument("--output", required=True, help="Output SRT path")
    args = parser.parse_args()

    srt_path = Path(args.srt)
    turns_path = Path(args.turns)
    entries = parse_srt(srt_path.read_text(encoding="utf-8"))
    turns = load_turns(turns_path)
    annotated = annotate(entries, turns)
    write_srt(annotated, Path(args.output))
    print(f"Wrote: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

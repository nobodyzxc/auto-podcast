#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
import csv
import tempfile
import typing
import collections
import importlib
import re


def overlap(a_start, a_end, b_start, b_end) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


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


def write_srt(turns, out_path: Path) -> None:
    lines = []
    idx = 1
    for t in turns:
        start = format_srt_ts(t["start"])
        end = format_srt_ts(t["end"])
        speaker = t["speaker"]
        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(f"{speaker}")
        lines.append("")
        idx += 1
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_transcript_srt(segments, out_path: Path) -> None:
    lines = []
    idx = 1
    for seg in segments:
        start = format_srt_ts(seg.get("start", 0))
        end = format_srt_ts(seg.get("end", 0))
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        speaker = seg.get("speaker") or "SPEAKER"
        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(f"{speaker}: {text}")
        lines.append("")
        idx += 1
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_csv(turns, out_path: Path) -> None:
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Start_Time", "End_Time", "Speaker_Label"])
        for t in turns:
            writer.writerow([f"{t['start']:.3f}", f"{t['end']:.3f}", t["speaker"]])


def replace_revisions(obj):
    if isinstance(obj, dict):
        new = {}
        for k, v in obj.items():
            key = "revision" if k == "revisions" else k
            new[key] = replace_revisions(v)
        return new
    if isinstance(obj, list):
        return [replace_revisions(v) for v in obj]
    return obj


def load_pipeline(model_id: str, token: str):
    from pyannote.audio import Pipeline
    import pyannote.audio.core.model as model_module
    import torch
    import omegaconf

    orig_from_pretrained = model_module.Model.from_pretrained
    orig_torch_load = torch.load

    def _patched_from_pretrained(cls, *args, **kwargs):
        if "revisions" in kwargs and "revision" not in kwargs:
            kwargs["revision"] = kwargs["revisions"]
        new_kwargs = {k: v for k, v in kwargs.items() if k != "revisions"}
        return orig_from_pretrained.__func__(cls, *args, **new_kwargs)

    model_module.Model.from_pretrained = classmethod(_patched_from_pretrained)

    def add_safe(obj):
        try:
            torch.serialization.add_safe_globals([obj])
        except Exception:
            pass

    for obj in [
        omegaconf.listconfig.ListConfig,
        omegaconf.base.ContainerMetadata,
        typing.Any,
        list,
        dict,
        collections.defaultdict,
    ]:
        add_safe(obj)

    def _patched_torch_load(*args, **kwargs):
        kwargs["weights_only"] = False
        return orig_torch_load(*args, **kwargs)

    torch.load = _patched_torch_load

    def resolve_global(name: str):
        if name == "list":
            return list
        if name == "dict":
            return dict
        if name == "typing.Any":
            return typing.Any
        if name == "collections.defaultdict":
            return collections.defaultdict
        parts = name.split(".")
        if len(parts) >= 2:
            module_name = ".".join(parts[:-1])
            attr = parts[-1]
            try:
                mod = importlib.import_module(module_name)
                return getattr(mod, attr, None)
            except Exception:
                return None
        return None

    def try_load(fn, max_retry: int = 5):
        for _ in range(max_retry):
            try:
                return fn()
            except Exception as exc:
                msg = str(exc)
                m = re.search(r"Unsupported global: GLOBAL ([\\w\\.]+)", msg)
                if not m:
                    raise
                obj = resolve_global(m.group(1))
                if obj is None:
                    raise
                add_safe(obj)
        return fn()

    try:
        return try_load(lambda: Pipeline.from_pretrained(model_id, use_auth_token=token))
    except TypeError:
        try:
            return try_load(lambda: Pipeline.from_pretrained(model_id, token=token))
        except TypeError:
            os.environ.setdefault("HUGGINGFACE_HUB_TOKEN", token)
            return try_load(lambda: Pipeline.from_pretrained(model_id))
        except ValueError as exc:
            if "Revisions must be passed" not in str(exc):
                raise
    # Workaround for config files that use "revisions" instead of "revision".
    from huggingface_hub import hf_hub_download
    import yaml

    config_path = hf_hub_download(repo_id=model_id, filename="config.yaml", token=token)
    config_data = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    config_data = replace_revisions(config_data)
    tmp_dir = Path(tempfile.mkdtemp(prefix="pyannote_cfg_"))
    fixed_path = tmp_dir / "config.yaml"
    fixed_path.write_text(yaml.safe_dump(config_data), encoding="utf-8")
    return Pipeline.from_pretrained(tmp_dir, token=token)


def main() -> int:
    parser = argparse.ArgumentParser(description="Speaker diarization with pyannote.")
    parser.add_argument("audio", help="Path to audio file")
    parser.add_argument("--out-dir", default="diarization")
    parser.add_argument("--rttm", action="store_true", help="Write RTTM file")
    parser.add_argument("--json", action="store_true", help="Write JSON turns file")
    parser.add_argument("--srt", action="store_true", help="Write SRT turns file")
    parser.add_argument("--csv", action="store_true", help="Write CSV turns file")
    parser.add_argument("--transcript", help="Whisper JSON transcript to tag with speakers")
    parser.add_argument(
        "--device",
        default="auto",
        help="Device to run on: auto, cpu, cuda, or cuda:0",
    )
    parser.add_argument("--num-threads", type=int, default=None)
    parser.add_argument("--interop-threads", type=int, default=None)
    args = parser.parse_args()

    try:
        from pyannote.audio import Pipeline  # noqa: F401
    except Exception:
        print(
            "Missing dependency: pyannote.audio. Install with:\n"
            "  pip install pyannote.audio\n"
            "Requires a Hugging Face token in HUGGINGFACE_TOKEN.",
            flush=True,
        )
        return 1

    token = os.environ.get("HUGGINGFACE_TOKEN") or os.environ.get("HF_TOKEN")
    if not token:
        print("Missing HUGGINGFACE_TOKEN env var.", flush=True)
        return 1

    audio_path = Path(args.audio)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        import torch
        if args.num_threads:
            torch.set_num_threads(args.num_threads)
        if args.interop_threads:
            torch.set_num_interop_threads(args.interop_threads)
    except Exception:
        pass

    pipeline = load_pipeline("pyannote/speaker-diarization", token)
    try:
        import torch

        device = args.device
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        pipeline.to(torch.device(device))
        print(f"Using device: {device}", flush=True)
    except Exception:
        pass
    diarization = pipeline(str(audio_path))

    turns = []
    for segment, _, speaker in diarization.itertracks(yield_label=True):
        turns.append(
            {
                "start": float(segment.start),
                "end": float(segment.end),
                "speaker": speaker,
            }
        )

    stem = audio_path.stem
    if args.rttm:
        rttm_path = out_dir / f"{stem}.rttm"
        with rttm_path.open("w", encoding="utf-8") as f:
            diarization.write_rttm(f)
        print(f"Wrote: {rttm_path}")
    if args.json or args.transcript:
        json_path = out_dir / f"{stem}_turns.json"
        json_path.write_text(json.dumps(turns, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote: {json_path}")
    if args.transcript:
        transcript_path = Path(args.transcript)
        data = json.loads(transcript_path.read_text(encoding="utf-8"))
        segments = data.get("segments") or []
        for seg in segments:
            s_start = float(seg.get("start", 0))
            s_end = float(seg.get("end", s_start))
            best = ("unknown", 0.0)
            for t in turns:
                ov = overlap(s_start, s_end, t["start"], t["end"])
                if ov > best[1]:
                    best = (t["speaker"], ov)
            seg["speaker"] = best[0]
        out_path = out_dir / f"{stem}_with_speakers.json"
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote: {out_path}")
        if args.srt:
            srt_path = out_dir / f"{stem}_with_speakers.srt"
            write_transcript_srt(segments, srt_path)
            print(f"Wrote: {srt_path}")
        if args.csv:
            csv_path = out_dir / f"{stem}_with_speakers.csv"
            write_csv(turns, csv_path)
            print(f"Wrote: {csv_path}")
    elif args.srt:
        srt_path = out_dir / f"{stem}_turns.srt"
        write_srt(turns, srt_path)
        print(f"Wrote: {srt_path}")
    if args.csv and not args.transcript:
        csv_path = out_dir / f"{stem}_turns.csv"
        write_csv(turns, csv_path)
        print(f"Wrote: {csv_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

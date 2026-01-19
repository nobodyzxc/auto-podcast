#!/usr/bin/env python3
import argparse
import json
import hashlib
import shutil
import subprocess
import math
import re
from collections import Counter, defaultdict
from pathlib import Path


PUNCT_END = set(".?!。！？；;…")

START_CONNECTIVES_EN = (
    "and",
    "but",
    "so",
    "because",
    "then",
    "also",
    "or",
    "however",
    "therefore",
    "thus",
    "anyway",
    "well",
)
END_CONNECTIVES_EN = (
    "and",
    "but",
    "so",
    "because",
    "then",
    "also",
    "or",
    "however",
    "therefore",
    "thus",
    "anyway",
)
START_CONNECTIVES_ZH = (
    "所以",
    "但是",
    "但",
    "然後",
    "然后",
    "而且",
    "不過",
    "不过",
    "因此",
    "於是",
    "于是",
    "另外",
    "總之",
    "总之",
    "其實",
    "其实",
    "再者",
    "接著",
    "接下来",
)
END_CONNECTIVES_ZH = (
    "所以",
    "但是",
    "但",
    "然後",
    "然后",
    "而且",
    "不過",
    "不过",
    "因此",
    "於是",
    "于是",
    "另外",
    "還有",
    "还有",
    "總之",
    "总之",
    "其實",
    "其实",
    "如果",
    "所以說",
    "所以说",
)

STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "but",
    "so",
    "to",
    "of",
    "in",
    "on",
    "at",
    "for",
    "with",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "you",
    "we",
    "i",
    "me",
    "my",
    "our",
    "your",
    "this",
    "that",
    "it",
    "its",
    "okay",
    "ok",
    "like",
    "um",
    "uh",
    "yeah",
    "ya",
    "嗯",
    "啊",
    "呀",
    "就是",
    "然後",
    "然后",
    "其實",
    "其实",
    "我",
    "你",
    "他",
    "她",
    "它",
    "我們",
    "我们",
    "你們",
    "你们",
    "大家",
    "這個",
    "这个",
    "那個",
    "那个",
}


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in re.finditer(r"[A-Za-z0-9']+|[\u4e00-\u9fff]+", text):
        token = match.group(0)
        if re.fullmatch(r"[A-Za-z0-9']+", token):
            token = token.lower()
        if token in STOPWORDS:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", token) and len(token) == 1:
            # Single CJK characters are often filler or noise.
            continue
        tokens.append(token)
    return tokens


def score_text(text: str) -> tuple[float, list[str]]:
    tokens = tokenize(text)
    if not tokens:
        return 0.0, []
    freq = Counter(tokens)
    unique = len(freq)
    total = sum(freq.values())
    numbers = sum(1 for t in tokens if t.isdigit())
    questions = text.count("?") + text.count("？")
    exclaims = text.count("!") + text.count("！")
    score = unique + 0.2 * total + 2.0 * numbers + 1.5 * questions + 1.0 * exclaims
    top_terms = [t for t, _ in freq.most_common(5)]
    return score, top_terms


def format_title(terms: list[str], text: str) -> str:
    if terms:
        return " / ".join(terms[:3])
    snippet = re.sub(r"\s+", "", text)
    return snippet[:12] if snippet else "Untitled"


def build_chunks(segments, gap_seconds: float) -> list[dict]:
    chunks: list[dict] = []
    cur = None
    last_end = None
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            last_end = seg.get("end")
            continue
        start = float(seg.get("start", 0))
        end = float(seg.get("end", start))
        if cur is None:
            cur = {"start": start, "end": end, "text": text}
        else:
            gap = 0.0 if last_end is None else max(0.0, start - last_end)
            if gap >= gap_seconds:
                chunks.append(cur)
                cur = {"start": start, "end": end, "text": text}
            else:
                cur["end"] = end
                cur["text"] += text
        last_end = end
        if text and text[-1] in PUNCT_END:
            chunks.append(cur)
            cur = None
    if cur is not None:
        chunks.append(cur)
    return chunks


def build_windows(chunks, target_seconds: float) -> list[dict]:
    windows: list[dict] = []
    n = len(chunks)
    for i in range(n):
        start = chunks[i]["start"]
        end = chunks[i]["end"]
        text = chunks[i]["text"]
        j = i + 1
        while j < n and (end - start) < target_seconds:
            end = chunks[j]["end"]
            text += chunks[j]["text"]
            j += 1
        duration = end - start
        if duration < target_seconds * 0.5 and i < n - 1:
            continue
        windows.append(
            {
                "start": start,
                "end": end,
                "duration": duration,
                "text": text,
                "chunk_start": i,
                "chunk_end": j - 1,
            }
        )
    return windows


def starts_with_connective(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    t_low = t.lower()
    for w in START_CONNECTIVES_EN:
        if t_low == w or t_low.startswith(w + " "):
            return True
    for w in START_CONNECTIVES_ZH:
        if t.startswith(w):
            return True
    return False


def ends_with_connective(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    t_low = t.lower()
    for w in END_CONNECTIVES_EN:
        if t_low == w or t_low.endswith(" " + w):
            return True
    for w in END_CONNECTIVES_ZH:
        if t.endswith(w):
            return True
    return False


def ends_with_punct(text: str) -> bool:
    t = text.strip()
    return bool(t) and t[-1] in PUNCT_END


def ensure_complete_windows(windows, chunks, target_seconds: float, mode: str) -> list[dict]:
    if mode == "off":
        return windows
    max_extra = target_seconds * (0.25 if mode == "soft" else 0.5)
    updated = []
    for w in windows:
        i = w["chunk_start"]
        j = w["chunk_end"]
        start = w["start"]
        end = w["end"]
        text = w["text"]

        start_text = chunks[i]["text"].strip()
        end_text = chunks[j]["text"].strip()

        if i > 0 and starts_with_connective(start_text):
            new_start = chunks[i - 1]["start"]
            if (end - new_start) <= target_seconds + max_extra:
                start = new_start
                text = chunks[i - 1]["text"] + text
                i -= 1

        if j < len(chunks) - 1 and (ends_with_connective(end_text) or not ends_with_punct(end_text)):
            new_end = chunks[j + 1]["end"]
            if (new_end - start) <= target_seconds + max_extra:
                end = new_end
                text = text + chunks[j + 1]["text"]
                j += 1

        updated.append(
            {
                "start": start,
                "end": end,
                "duration": end - start,
                "text": text,
                "chunk_start": i,
                "chunk_end": j,
            }
        )
    return updated


def select_top_windows(windows, target_seconds: float, top_n: int) -> list[dict]:
    scored = []
    for w in windows:
        base, terms = score_text(w["text"])
        duration_penalty = abs(w["duration"] - target_seconds) * 0.1
        score = base - duration_penalty
        scored.append((score, terms, w))
    scored.sort(key=lambda x: x[0], reverse=True)
    selected: list[dict] = []
    for score, terms, w in scored:
        overlap = False
        for s in selected:
            if min(w["end"], s["end"]) - max(w["start"], s["start"]) > target_seconds * 0.5:
                overlap = True
                break
        if overlap:
            continue
        w["score"] = round(score, 3)
        w["title"] = format_title(terms, w["text"])
        selected.append(w)
        if len(selected) >= top_n:
            break
    return selected


def try_embed_texts(texts: list[str], model_name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except Exception:
        return None
    model = SentenceTransformer(model_name)
    return model.encode(texts, normalize_embeddings=True)


def try_cluster_embeddings(embeddings, cluster_k: int | None):
    try:
        import numpy as np
        from sklearn.cluster import KMeans
    except Exception:
        return None
    if embeddings is None:
        return None
    n = len(embeddings)
    if n == 0:
        return []
    k = cluster_k or max(2, min(8, int(math.sqrt(n))))
    k = min(k, n)
    data = np.asarray(embeddings)
    labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(data)
    return labels.tolist()


def select_with_clusters(windows, labels, top_n: int, target_seconds: float):
    by_cluster = defaultdict(list)
    for w, label in zip(windows, labels):
        by_cluster[label].append(w)
    ranked_clusters = []
    for label, items in by_cluster.items():
        best = select_top_windows(items, target_seconds, 1)
        if best:
            ranked_clusters.append((best[0]["score"], label))
    ranked_clusters.sort(key=lambda x: x[0], reverse=True)
    selected = []
    used = set()
    for _, label in ranked_clusters:
        if label in used:
            continue
        best = select_top_windows(by_cluster[label], target_seconds, 1)
        if best:
            selected.append(best[0])
            used.add(label)
        if len(selected) >= top_n:
            return selected
    if len(selected) < top_n:
        extra = select_top_windows(windows, target_seconds, top_n)
        for w in extra:
            if w not in selected:
                selected.append(w)
            if len(selected) >= top_n:
                break
    return selected


def detect_player() -> str | None:
    if shutil.which("mpv"):
        return "mpv"
    if shutil.which("ffplay"):
        return "ffplay"
    return None


def play_audio(player: str, media_path: str, start: float, end: float) -> None:
    if player == "mpv":
        subprocess.run(
            [
                "mpv",
                "--no-video",
                "--quiet",
                f"--start={start:.3f}",
                f"--end={end:.3f}",
                media_path,
            ],
            check=False,
        )
        return
    if player == "ffplay":
        duration = max(0.0, end - start)
        subprocess.run(
            [
                "ffplay",
                "-autoexit",
                "-nodisp",
                "-loglevel",
                "quiet",
                "-ss",
                f"{start:.3f}",
                "-t",
                f"{duration:.3f}",
                media_path,
            ],
            check=False,
        )


def interactive_adjust(
    selected,
    chunks,
    target_seconds: float,
    context_chars: int,
    media_path: str | None,
    auto_play: bool,
) -> list[dict]:
    max_extra = target_seconds * 0.5
    updated = []
    player = detect_player() if media_path else None
    for w in selected:
        start = float(w["start"])
        end = float(w["end"])
        text = (w.get("text") or "").strip()
        print("")
        while True:
            start = float(w["start"])
            end = float(w["end"])
            text = (w.get("text") or "").strip()
            duration = end - start
            warn = ""
            if duration > target_seconds + max_extra:
                warn = f" (over target by {duration - target_seconds:.1f}s)"
            print(f"[{start:.2f} -> {end:.2f}] len={duration:.1f}s{warn}")
            i = int(w.get("chunk_start", 0))
            j = int(w.get("chunk_end", 0))
            head_chunks = [chunks[i]]
            tail_chunks = [chunks[j]]
            print("HEAD:")
            for c in head_chunks:
                head_text = c["text"].strip()
                print(f"  [{c['start']:.2f} -> {c['end']:.2f}] {head_text}")
            print("")
            print("TAIL:")
            for c in tail_chunks:
                tail_text = c["text"].strip()
                print(f"  [{c['start']:.2f} -> {c['end']:.2f}] {tail_text}")
            if auto_play and player and media_path:
                play_audio(player, media_path, start, end)
            ans = input("Adjust? play/head/tail/back/forward/trim/skip/next [p/h/a/b/e/t/s/n] ").strip().lower()
            if ans == "p" and player and media_path:
                play_audio(player, media_path, start, end)
                continue
            if ans == "h" and player and media_path:
                h_start = float(head_chunks[0]["start"])
                h_end = float(head_chunks[-1]["end"])
                play_audio(player, media_path, h_start, h_end)
                continue
            if ans == "a" and player and media_path:
                t_start = float(tail_chunks[0]["start"])
                t_end = float(tail_chunks[-1]["end"])
                play_audio(player, media_path, t_start, t_end)
                continue
            if ans == "n":
                updated.append(w)
                break
            if ans == "s":
                break
            if ans == "t":
                j = int(w.get("chunk_end", 0))
                i = int(w.get("chunk_start", 0))
                if j > i:
                    new_end = float(chunks[j - 1]["end"])
                    w["end"] = new_end
                    w["duration"] = new_end - start
                    w["text"] = w["text"][: max(0, len(w["text"]) - len(chunks[j]["text"]))]
                    w["chunk_end"] = j - 1
                else:
                    print("Cannot trim further.")
                continue
            if ans == "b":
                i = int(w.get("chunk_start", 0))
                if i > 0:
                    new_start = float(chunks[i - 1]["start"])
                    w["start"] = new_start
                    w["duration"] = end - new_start
                    w["text"] = chunks[i - 1]["text"] + text
                    w["chunk_start"] = i - 1
                else:
                    print("No previous chunk to extend.")
                continue
            if ans == "e":
                j = int(w.get("chunk_end", 0))
                if j < len(chunks) - 1:
                    new_end = float(chunks[j + 1]["end"])
                    w["end"] = new_end
                    w["duration"] = new_end - start
                    w["text"] = text + chunks[j + 1]["text"]
                    w["chunk_end"] = j + 1
                else:
                    print("No next chunk to extend.")
                continue
            print("Unknown option.")
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate shorts candidates from Whisper JSON.")
    parser.add_argument("input", help="Whisper JSON transcript path")
    parser.add_argument("--output", default=None, help="Output JSON path")
    parser.add_argument("--short-seconds", type=float, default=60.0)
    parser.add_argument("--gap-seconds", type=float, default=0.6)
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument(
        "--ensure-complete",
        choices=["off", "soft", "strict"],
        default="off",
        help="Adjust boundaries to avoid mid-sentence starts/ends",
    )
    parser.add_argument("--interactive-qa", action="store_true", help="Interactive adjust before output")
    parser.add_argument("--qa-context-chars", type=int, default=100)
    parser.add_argument("--qa-media", default=None, help="Media path for QA audio playback")
    parser.add_argument("--qa-auto-play", action="store_true", help="Auto-play each candidate during QA")
    parser.add_argument("--use-embeddings", action="store_true", help="Cluster candidates with embeddings")
    parser.add_argument("--embed-model", default="intfloat/multilingual-e5-small")
    parser.add_argument("--cluster-k", type=int, default=None)
    parser.add_argument("--embeddings-cache", default=None, help="Path to embedding cache JSON")
    parser.add_argument("--no-embeddings-cache", action="store_true", help="Disable embedding cache")
    args = parser.parse_args()

    input_path = Path(args.input)
    data = json.loads(input_path.read_text(encoding="utf-8"))
    segments = data.get("segments") or []
    if not segments:
        print("No segments found.")
        return 1

    chunks = build_chunks(segments, args.gap_seconds)
    windows = build_windows(chunks, args.short_seconds)
    windows = ensure_complete_windows(windows, chunks, args.short_seconds, args.ensure_complete)
    selected = select_top_windows(windows, args.short_seconds, args.top_n)
    if args.use_embeddings:
        texts = [w["text"] for w in windows]
        cache_path = None
        cache_key = hashlib.sha256(
            (args.embed_model + "\n" + "\n".join(texts)).encode("utf-8")
        ).hexdigest()
        if not args.no_embeddings_cache:
            cache_path = (
                Path(args.embeddings_cache)
                if args.embeddings_cache
                else input_path.with_suffix(".embeddings.json")
            )
        embeddings = None
        if cache_path and cache_path.exists():
            try:
                cache = json.loads(cache_path.read_text(encoding="utf-8"))
                if cache.get("key") == cache_key:
                    embeddings = cache.get("embeddings")
            except Exception:
                embeddings = None
        if embeddings is None:
            embeddings = try_embed_texts(texts, args.embed_model)
            if embeddings is not None and cache_path:
                if hasattr(embeddings, "tolist"):
                    embeddings = embeddings.tolist()
                cache_path.write_text(
                    json.dumps(
                        {"key": cache_key, "model": args.embed_model, "embeddings": embeddings},
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
        labels = try_cluster_embeddings(embeddings, args.cluster_k)
        if labels:
            selected = select_with_clusters(windows, labels, args.top_n, args.short_seconds)

    if args.interactive_qa:
        selected = interactive_adjust(
            selected,
            chunks,
            args.short_seconds,
            args.qa_context_chars,
            args.qa_media,
            args.qa_auto_play,
        )

    out = {
        "source": str(input_path),
        "short_seconds": args.short_seconds,
        "gap_seconds": args.gap_seconds,
        "candidates": selected,
    }

    if args.output:
        output_path = Path(args.output)
        output_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote: {output_path}")
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

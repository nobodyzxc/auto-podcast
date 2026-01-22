#!/usr/bin/env python3
import argparse
import json
import hashlib
import shutil
import subprocess
import math
import re
import sys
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
        selected_indices = list(range(i, j))
        windows.append(
            {
                "start": start,
                "end": end,
                "duration": duration,
                "text": text,
                "chunk_start": i,
                "chunk_end": j - 1,
                "selected_chunks": selected_indices,
                "selected_ranges": _ranges_from_indices(selected_indices, chunks),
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
        selected = _get_selected_indices(w, chunks)
        if not selected:
            continue
        start_idx = selected[0]
        end_idx = selected[-1]
        start = float(chunks[start_idx]["start"])
        end = float(chunks[end_idx]["end"])
        start_text = chunks[start_idx]["text"].strip()
        end_text = chunks[end_idx]["text"].strip()

        if start_idx > 0 and starts_with_connective(start_text):
            new_start = float(chunks[start_idx - 1]["start"])
            if (end - new_start) <= target_seconds + max_extra:
                selected.insert(0, start_idx - 1)
                start_idx = selected[0]
                start = new_start
                start_text = chunks[start_idx]["text"].strip()

        if end_idx < len(chunks) - 1 and (ends_with_connective(end_text) or not ends_with_punct(end_text)):
            new_end = float(chunks[end_idx + 1]["end"])
            if (new_end - start) <= target_seconds + max_extra:
                selected.append(end_idx + 1)
                end_idx = selected[-1]
                end = new_end
                end_text = chunks[end_idx]["text"].strip()

        new_window = {"selected_chunks": selected}
        _rebuild_window_from_chunks(new_window, chunks)
        updated.append(new_window)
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


def play_audio(player: str, media_path: str, start: float, end: float, block: bool = True):
    cmd: list[str] | None = None
    duration = max(0.0, end - start)
    if player == "mpv":
        cmd = [
            "mpv",
            "--no-video",
            "--quiet",
            "--input-terminal=no",
            "--force-window=no",
            "--idle=no",
            f"--start={start:.3f}",
            f"--end={end:.3f}",
            media_path,
        ]
    elif player == "ffplay":
        cmd = [
            "ffplay",
            "-autoexit",
            "-nodisp",
            "-loglevel",
            "quiet",
            "-nostdin",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            media_path,
        ]
    if not cmd:
        return None
    if block:
        subprocess.run(cmd, check=False)
        return None
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def format_ts(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds - h * 3600 - m * 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def _rebuild_window_from_chunks(window: dict, chunks) -> None:
    indices = _get_selected_indices(window, chunks)
    if not indices:
        return
    ranges = _ranges_from_indices(indices, chunks)
    window["selected_ranges"] = ranges
    window["chunk_start"] = indices[0]
    window["chunk_end"] = indices[-1]
    window["text"] = "".join(chunks[idx].get("text") or "" for idx in indices)
    if ranges:
        window["start"] = ranges[0]["start"]
        window["end"] = ranges[-1]["end"]
        window["duration"] = sum(max(0.0, r["end"] - r["start"]) for r in ranges)
    else:
        start_chunk = chunks[indices[0]]
        end_chunk = chunks[indices[-1]]
        window["start"] = float(start_chunk.get("start", 0.0))
        window["end"] = float(end_chunk.get("end", start_chunk.get("end", 0.0)))
        window["duration"] = float(window["end"]) - float(window["start"])


def _get_selected_indices(window: dict, chunks) -> list[int]:
    n = len(chunks)
    raw = window.get("selected_chunks")
    if raw:
        norm: set[int] = set()
        for item in raw:
            try:
                norm.add(int(item))
            except Exception:
                continue
        indices = sorted(i for i in norm if 0 <= i < n)
    else:
        start_idx = int(window.get("chunk_start", 0))
        end_idx = int(window.get("chunk_end", start_idx))
        start_idx = max(0, min(start_idx, max(0, n - 1)))
        end_idx = max(start_idx, min(end_idx, max(0, n - 1)))
        indices = list(range(start_idx, min(n, end_idx + 1)))
    if not indices and n:
        fallback = max(0, min(int(window.get("chunk_start", 0)), n - 1))
        indices = [fallback]
    window["selected_chunks"] = indices
    return indices


def _ranges_from_indices(indices: list[int], chunks) -> list[dict]:
    ranges: list[dict] = []
    if not indices:
        return ranges
    prev_idx = indices[0]
    cur_start = float(chunks[prev_idx].get("start", 0.0))
    cur_end = float(chunks[prev_idx].get("end", cur_start))
    for idx in indices[1:]:
        chunk = chunks[idx]
        start = float(chunk.get("start", 0.0))
        end = float(chunk.get("end", start))
        if idx == prev_idx + 1:
            cur_end = end
        else:
            ranges.append({"start": cur_start, "end": cur_end})
            cur_start = start
            cur_end = end
        prev_idx = idx
    ranges.append({"start": cur_start, "end": cur_end})
    return ranges


def trim_window_tail(window: dict, chunks) -> bool:
    selected = _get_selected_indices(window, chunks)
    if len(selected) <= 1:
        return False
    selected.pop()
    window["selected_chunks"] = selected
    _rebuild_window_from_chunks(window, chunks)
    return True


def extend_window_back(window: dict, chunks) -> bool:
    selected = _get_selected_indices(window, chunks)
    start_idx = selected[0]
    if start_idx <= 0:
        return False
    selected.insert(0, start_idx - 1)
    window["selected_chunks"] = selected
    _rebuild_window_from_chunks(window, chunks)
    return True


def extend_window_forward(window: dict, chunks) -> bool:
    selected = _get_selected_indices(window, chunks)
    last_idx = selected[-1]
    if last_idx >= len(chunks) - 1:
        return False
    selected.append(last_idx + 1)
    window["selected_chunks"] = selected
    _rebuild_window_from_chunks(window, chunks)
    return True


def interactive_adjust(
    selected,
    chunks,
    target_seconds: float,
    context_chars: int,
    media_path: str | None,
    auto_play: bool,
    ui_mode: str = "auto",
) -> list[dict]:
    player = detect_player() if media_path else None
    mode = (ui_mode or "auto").lower()
    if mode not in {"auto", "cli", "tui"}:
        mode = "auto"
    if mode == "auto":
        mode = "tui" if _tui_available() else "cli"
    force_tui = mode == "tui"
    if mode in {"auto", "tui"}:
        updated = interactive_adjust_tui(
            selected,
            chunks,
            target_seconds,
            context_chars,
            media_path,
            auto_play,
            player,
            force=force_tui,
        )
        if updated is not None:
            return updated
        if force_tui:
            raise SystemExit(
                "--qa-ui tui 需要互動式終端（TTY）與 curses，請直接在本機終端執行或改用 --qa-ui cli。"
            )
        print("TUI unavailable, falling back to CLI.")
    return interactive_adjust_cli(
        selected,
        chunks,
        target_seconds,
        context_chars,
        media_path,
        auto_play,
        player,
    )


def interactive_adjust_cli(
    selected,
    chunks,
    target_seconds: float,
    context_chars: int,
    media_path: str | None,
    auto_play: bool,
    player: str | None,
) -> list[dict]:
    del context_chars  # Unused in CLI mode.
    max_extra = target_seconds * 0.5
    updated = []
    for w in selected:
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
            selected_idxs = _get_selected_indices(w, chunks)
            head_chunks = [chunks[selected_idxs[0]]] if selected_idxs else []
            tail_chunks = [chunks[selected_idxs[-1]]] if selected_idxs else []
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
                if not trim_window_tail(w, chunks):
                    print("Cannot trim further.")
                continue
            if ans == "b":
                if not extend_window_back(w, chunks):
                    print("No previous chunk to extend.")
                continue
            if ans == "e":
                if not extend_window_forward(w, chunks):
                    print("No next chunk to extend.")
                continue
            print("Unknown option.")
    return updated


def _tui_available() -> bool:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    try:
        import curses  # noqa: F401
    except Exception:
        return False
    return True


def interactive_adjust_tui(
    selected,
    chunks,
    target_seconds: float,
    context_chars: int,
    media_path: str | None,
    auto_play: bool,
    player: str | None,
    force: bool = False,
) -> list[dict] | None:
    if not _tui_available():
        if force:
            print("TUI 需要互動式終端與 curses，偵測失敗。", file=sys.stderr)
        return None
    try:
        import curses
    except Exception as exc:
        print(f"TUI error: {exc}", file=sys.stderr)
        return None

    controller = _QAController(
        selected,
        chunks,
        target_seconds,
        context_chars,
        media_path,
        auto_play,
        player,
        curses,
    )

    def runner(stdscr):
        return controller.run(stdscr)

    try:
        return curses.wrapper(runner)
    except Exception as exc:
        print(f"TUI error: {exc}", file=sys.stderr)
        return None


class _QAController:
    def __init__(
        self,
        selected,
        chunks,
        target_seconds: float,
        context_chars: int,
        media_path: str | None,
        auto_play: bool,
        player: str | None,
        curses_mod,
    ) -> None:
        self.selected = selected
        self.chunks = chunks
        self.target_seconds = target_seconds
        self.context_chars = context_chars
        self.media_path = media_path
        self.player = player
        self.curses = curses_mod
        self.accepted: list[dict] = []
        self.idx = 0
        self.status = ""
        self.max_extra = target_seconds * 0.5
        self.auto_play_enabled = bool(auto_play and player and media_path)
        self.auto_play_idx: int | None = None
        self.cursor = 0
        self.list_top = 0
        self.viewport_rows = 1
        self.play_marker: int | None = None
        self.active_candidate = -1
        self.play_proc = None
        self.play_label = None

    def current(self) -> dict | None:
        if self.idx >= len(self.selected):
            return None
        return self.selected[self.idx]

    def run(self, stdscr):
        curses = self.curses
        curses.curs_set(0)
        stdscr.nodelay(False)
        while True:
            candidate = self.current()
            if candidate is None:
                self._render_done(stdscr)
                stdscr.refresh()
                curses.napms(300)
                self._stop_playback()
                return self.accepted
            stdscr.erase()
            self._render_candidate(stdscr, candidate)
            stdscr.refresh()
            self._maybe_auto_play(candidate)
            self._poll_playback()
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            str_key = key.lower() if isinstance(key, str) else None
            if (str_key in ("n", "y")) or (isinstance(key, str) and ord(key) == 19):
                self._accept_current()
                continue
            if str_key == "s":
                self._skip_current()
                continue
            if (str_key == "j") or key == curses.KEY_DOWN:
                self._move_cursor(1)
                continue
            if (str_key == "k") or key == curses.KEY_UP:
                self._move_cursor(-1)
                continue
            if key == curses.KEY_NPAGE:
                self._move_cursor(self.viewport_rows)
                continue
            if key == curses.KEY_PPAGE:
                self._move_cursor(-self.viewport_rows)
                continue
            if str_key == " ":
                self._play_chunk(candidate, self.cursor)
                continue
            if str_key == "t":
                if not trim_window_tail(candidate, self.chunks):
                    self.status = "Cannot trim further"
                else:
                    self.status = "Trimmed tail"
                continue
            if str_key == "b":
                if not extend_window_back(candidate, self.chunks):
                    self.status = "No previous chunk"
                else:
                    self.status = "Extended backward"
                continue
            if str_key == "e":
                if not extend_window_forward(candidate, self.chunks):
                    self.status = "No next chunk"
                else:
                    self.status = "Extended forward"
                continue
            if str_key == "p":
                self._play_segment(candidate, candidate["start"], candidate["end"], label="clip")
                continue
            if str_key == "h":
                idx = int(candidate.get("chunk_start", 0))
                self._play_chunk(candidate, idx, label="head")
                continue
            if str_key == "a":
                idx = int(candidate.get("chunk_end", 0))
                self._play_chunk(candidate, idx, label="tail")
                continue
            if str_key == "c":
                self._select_only_current(candidate)
                continue
            if (
                str_key in {"x", "*", "\n"}
                or key in {curses.KEY_ENTER, curses.KEY_BTAB, "\t"}
            ):
                self._toggle_chunk(candidate)
                continue
            self.status = "Unknown key"

    def _accept_current(self) -> None:
        cand = self.current()
        if cand is None:
            return
        self.accepted.append(cand)
        self.idx += 1
        self.auto_play_idx = None
        self.status = "Accepted"
        self._stop_playback()

    def _skip_current(self) -> None:
        self.idx += 1
        self.auto_play_idx = None
        self.status = "Skipped"
        self._stop_playback()

    def _play_segment(self, candidate, start, end, label: str, marker: int | None = None) -> None:
        self._start_playback(start, end, label, marker)

    def _maybe_auto_play(self, candidate) -> None:
        if not self.auto_play_enabled:
            return
        if self.auto_play_idx == self.idx:
            return
        self.auto_play_idx = self.idx
        start_idx = int(candidate.get("chunk_start", 0))
        self.status = "Auto-playing clip"
        self._start_playback(candidate["start"], candidate["end"], "clip", marker=start_idx)

    def _render_candidate(self, stdscr, candidate) -> None:
        curses = self.curses
        height, width = stdscr.getmaxyx()
        if self.active_candidate != self.idx:
            self._focus_candidate(candidate)
        total_chunks = len(self.chunks)
        height = max(6, height)
        width = max(40, width)
        y = 0
        score = candidate.get("score")
        score_txt = f" score={score:.1f}" if isinstance(score, (int, float)) else ""
        header = f"Candidate {self.idx + 1}/{len(self.selected)}{score_txt} Accepted={len(self.accepted)}"
        y = self._add_line(stdscr, y, header, width, curses.A_BOLD)
        start = float(candidate["start"])
        end = float(candidate["end"])
        duration = end - start
        warn = ""
        if duration > self.target_seconds + self.max_extra:
            warn = f" OVER by {duration - self.target_seconds:.1f}s"
        info = (
            f"Range {format_ts(start)} -> {format_ts(end)}  len={duration:.1f}s"
            f" (target {self.target_seconds:.1f}s){warn}"
        )
        y = self._add_line(stdscr, y, info, width)
        selected = _get_selected_indices(candidate, self.chunks)
        selected_set = set(selected)
        if selected:
            if len(selected) <= 8:
                indices_repr = ", ".join(str(i) for i in selected)
            else:
                indices_repr = ", ".join(str(i) for i in selected[:3]) + " … " + ", ".join(
                    str(i) for i in selected[-3:]
                )
            chunk_info = (
                f"Lines selected: {len(selected)} ({indices_repr}) / total {total_chunks}"
            )
        else:
            chunk_info = "No chunks"
        y = self._add_line(stdscr, y, chunk_info, width)
        y = self._add_line(stdscr, y, "", width)
        list_height = max(1, height - y - 4)
        self.viewport_rows = list_height
        if total_chunks:
            self.cursor = max(0, min(self.cursor, total_chunks - 1))
        else:
            self.cursor = 0
        self._ensure_cursor_visible()
        max_top = max(0, total_chunks - list_height)
        self.list_top = max(0, min(self.list_top, max_top))
        base_width = max(10, width - 30)
        char_limit = max(0, self.context_chars)
        text_width = min(base_width, char_limit) if char_limit else base_width
        for row in range(list_height):
            idx = self.list_top + row
            if idx >= total_chunks:
                y = self._add_line(stdscr, y, "", width)
                continue
            chunk = self.chunks[idx]
            cursor_flag = ">" if idx == self.cursor else " "
            sel_flag = "*" if idx in selected_set else " "
            play_flag = "->" if idx == self.play_marker else "  "
            prefix = f"{cursor_flag}{sel_flag}{play_flag}"
            ts = f"{format_ts(chunk.get('start', 0))}-{format_ts(chunk.get('end', 0))}"
            text = (chunk.get("text") or "").strip().replace("\n", " ")
            if len(text) > text_width:
                text = text[: max(0, text_width - 3)] + "..."
            line = f"{prefix} {ts} {text}"
            attr = 0
            if idx == self.cursor:
                attr |= curses.A_REVERSE
            elif idx in selected_set:
                attr |= curses.A_BOLD
            y = self._add_line(stdscr, y, line, width, attr)
        controls = (
            "Controls: Tab/n=accept s=skip b=extend-back e=extend-fwd t=trim-tail "
            "j/k=scroll PgUp/PgDn=page space=play/pause line enter/*/x=toggle line c=only-this-line p=clip h=head a=tail q=quit"
        )
        self._add_line(stdscr, height - 3, controls, width)
        player_info = "Audio: "
        if self.player and self.media_path:
            player_info += f"{self.player} (auto={'on' if self.auto_play_enabled else 'off'})"
        else:
            player_info += "unavailable"
        self._add_line(stdscr, height - 2, player_info, width)
        status = self.status or ""
        cursor_hint = f"cursor={self.cursor}" if total_chunks else ""
        status_line = f"Status: {status} {cursor_hint}".strip()
        self._add_line(stdscr, height - 1, status_line, width)

    def _render_done(self, stdscr) -> None:
        stdscr.erase()
        msg = f"Done. Accepted {len(self.accepted)} clip(s)."
        self._add_line(stdscr, 0, msg, stdscr.getmaxyx()[1])

    def _add_line(self, stdscr, y: int, text: str, width: int, attr: int = 0) -> int:
        if y >= stdscr.getmaxyx()[0]:
            return y
        text = text[: width - 1] if width > 1 else text
        try:
            stdscr.addnstr(y, 0, text, width - 1 if width > 1 else 0, attr)
        except Exception:
            pass
        return y + 1

    def _move_cursor(self, delta: int) -> None:
        if not self.chunks:
            return
        self.cursor = max(0, min(len(self.chunks) - 1, self.cursor + delta))
        self._ensure_cursor_visible()

    def _ensure_cursor_visible(self) -> None:
        rows = max(1, self.viewport_rows)
        if self.cursor < self.list_top:
            self.list_top = self.cursor
        elif self.cursor >= self.list_top + rows:
            self.list_top = self.cursor - rows + 1
        max_top = max(0, len(self.chunks) - rows)
        self.list_top = max(0, min(self.list_top, max_top))

    def _play_chunk(self, candidate: dict, idx: int, label: str | None = None) -> None:
        if not self.player or not self.media_path or not self.chunks:
            self.status = "No audio player available"
            return
        idx = max(0, min(idx, len(self.chunks) - 1))
        chunk = self.chunks[idx]
        name = label or f"line {idx}"
        if self.play_proc and self.play_marker == idx:
            self._stop_playback()
            self.status = "Paused line"
            return
        self._start_playback(chunk.get("start", 0), chunk.get("end", 0), name, marker=idx)

    def _focus_candidate(self, candidate: dict) -> None:
        total = len(self.chunks)
        if total == 0:
            self.cursor = 0
            self.list_top = 0
            self.active_candidate = self.idx
            self.play_marker = None
            return
        start_idx = int(candidate.get("chunk_start", 0))
        start_idx = max(0, min(start_idx, total - 1))
        self.cursor = start_idx
        self.list_top = start_idx
        self.play_marker = None
        self.active_candidate = self.idx

    def _start_playback(self, start, end, label: str, marker: int | None) -> None:
        if not self.player or not self.media_path:
            self.status = "No audio player available"
            return
        self._stop_playback()
        proc = play_audio(
            self.player,
            self.media_path,
            float(start),
            float(end),
            block=False,
        )
        if proc is None:
            self.status = "Failed to start player"
            return
        self.play_proc = proc
        self.play_marker = marker
        self.play_label = label
        self.status = f"Playing {label}"

    def _stop_playback(self) -> None:
        if self.play_proc and self.play_proc.poll() is None:
            self.play_proc.terminate()
            try:
                self.play_proc.wait(timeout=1.0)
            except Exception:
                pass
        self.play_proc = None
        self.play_marker = None
        self.play_label = None

    def _poll_playback(self) -> None:
        if self.play_proc and self.play_proc.poll() is not None:
            self.play_proc = None
            self.play_marker = None

    def _toggle_chunk(self, candidate: dict) -> None:
        if not self.chunks:
            return
        idx = self.cursor
        selected = _get_selected_indices(candidate, self.chunks)
        if idx in selected:
            if len(selected) == 1:
                self.status = "Clip must keep at least one line"
                return
            selected = [i for i in selected if i != idx]
            candidate["selected_chunks"] = selected
            self.status = "Removed line"
        else:
            selected.append(idx)
            selected = sorted(set(selected))
            candidate["selected_chunks"] = selected
            self.status = "Added line"
        _rebuild_window_from_chunks(candidate, self.chunks)
        self.play_marker = None
        self.active_candidate = self.idx

    def _select_only_current(self, candidate: dict) -> None:
        if not self.chunks:
            return
        idx = self.cursor
        candidate["selected_chunks"] = [idx]
        _rebuild_window_from_chunks(candidate, self.chunks)
        self.play_marker = None
        self._start_playback(
            candidate["start"],
            candidate["end"],
            label=f"line {idx}",
            marker=idx,
        )
        self.active_candidate = self.idx
        self.status = "Selected only this line"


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
    parser.add_argument(
        "--qa-ui",
        choices=["auto", "cli", "tui"],
        default="auto",
        help="UI mode for interactive QA",
    )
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
            args.qa_ui,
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

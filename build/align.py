"""文本 × Whisper 词级时间戳对齐：脚本 token 流与 ASR token 流做全局 DP 对齐，
再把每个单元的边界吸附到静音间隙（-52dB，≥0.10s）。

用法：
    python build/align.py lesson.json words.json kitchen-16k.wav -o clips.json

需要：numpy；wav 须为 16kHz 单声道 16-bit（afconvert 生成）。
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import unicodedata
import wave

import numpy as np

from parse_lesson import plain


def norm(s: str) -> list[str]:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", s)


def build_units(lesson: dict) -> list[dict]:
    """按音频朗读顺序构造脚本单元（词 → 短语 → 故事 → 对白 → IELTS）。"""
    units: list[dict] = []

    def add(kind: str, ref: str, text: str, clickable: bool = True, speaker: str | None = None):
        units.append({
            "kind": kind,
            "ref": ref,
            "text": text,
            "tokens": norm(text),
            "clickable": clickable,
            "speaker": speaker,
        })

    add("header", "h_part1", "Part one, vocabulary.", clickable=False)
    for i, w in enumerate(lesson["words"]):
        add("word", f"w{i}", w["word"])

    add("header", "h_part2", "Part two, phrases.", clickable=False)
    for i, p in enumerate(lesson["phrases"]):
        add("phrase", f"p{i}", p["phrase"])

    add("header", "h_part3", f"Part three. Story. {lesson['story_title']}.", clickable=False)
    for i, s in enumerate(lesson["story_sentences"]):
        add("sentence", f"s{i}", s)

    add("header", "h_part4", "Part four. Dialogue.", clickable=False)
    for i, d in enumerate(lesson["dialogue"]):
        add("dialogue", f"d{i}", plain(d["text"]), speaker=d["speaker"])

    for qi, item in enumerate(lesson.get("ielts", [])):
        add("header", f"h_ielts{qi}", f"Sample answer for IELTS speaking. {item['question']}", clickable=True)
        for si, s in enumerate(item["sentences"]):
            add("ielts", f"a{qi}_{si}", s)

    return units


def _silence_gaps(x: np.ndarray, sr: int, th_db: float = -52.0, minlen: float = 0.10):
    hop = 0.01
    frame_len = int(sr * hop)
    nfr = len(x) // frame_len
    rms = np.array([np.sqrt(np.mean(x[k * frame_len:(k + 1) * frame_len] ** 2)) for k in range(nfr)])
    db = 20 * np.log10(rms + 1e-9)
    sil = db < th_db
    out, k = [], 0
    while k < nfr:
        if sil[k]:
            j2 = k
            while j2 < nfr and sil[j2]:
                j2 += 1
            if (j2 - k) * hop >= minlen:
                out.append((k * hop, j2 * hop))
            k = j2
        else:
            k += 1
    return out, db, hop, nfr


def align_lesson(lesson: dict, asr: dict, wav_path: str) -> dict:
    units = build_units(lesson)

    # 展开脚本 token 流
    S = []
    for ui, u in enumerate(units):
        for t in u["tokens"]:
            S.append((ui, t))

    # ASR token 流
    A = []
    for seg in asr["segments"]:
        for w in seg["words"]:
            for t in norm(w["w"]):
                A.append((t, w["s"], w["e"]))

    print(f"script tokens={len(S)} units={len(units)} asr tokens={len(A)}")

    # 全局 DP 对齐
    n, m = len(S), len(A)
    MATCH, FUZZY, MIS, GAP = 3.0, 1.8, -1.2, -1.5

    def sim(a: str, b: str) -> float:
        if a == b:
            return MATCH
        if min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8:
            return FUZZY
        return MIS

    NEG = -1e9
    dp = np.full((n + 1, m + 1), NEG, dtype=np.float32)
    bt = np.zeros((n + 1, m + 1), dtype=np.int8)  # 1 diag, 2 up (script gap), 3 left (asr gap)
    dp[0, 0] = 0
    for i in range(1, n + 1):
        dp[i, 0] = i * GAP
        bt[i, 0] = 2
    for j in range(1, m + 1):
        dp[0, j] = j * GAP
        bt[0, j] = 3
    for i in range(1, n + 1):
        a = S[i - 1][1]
        for j in range(1, m + 1):
            b = A[j - 1][0]
            d = dp[i - 1, j - 1] + sim(a, b)
            u = dp[i - 1, j] + GAP
            l = dp[i, j - 1] + GAP
            if d >= u and d >= l:
                dp[i, j], bt[i, j] = d, 1
            elif u >= l:
                dp[i, j], bt[i, j] = u, 2
            else:
                dp[i, j], bt[i, j] = l, 3

    pairs = []
    i, j = n, m
    while i > 0 or j > 0:
        b = bt[i, j]
        if b == 1:
            pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif b == 2:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    print("aligned pairs:", len(pairs), "score:", float(dp[n, m]))

    matched = {ui: [] for ui in range(len(units))}
    for si, aj in pairs:
        ui, tok = S[si]
        matched[ui].append((tok, A[aj][0], A[aj][1], A[aj][2]))

    for ui, u in enumerate(units):
        mlist = matched[ui]
        u["matched"] = len(mlist)
        u["total"] = len(u["tokens"])
        u["t0"] = mlist[0][2] if mlist else None
        u["t1"] = mlist[-1][3] if mlist else None

    # 未匹配单元：在前后已匹配时间之间插值，避免边界倒挂 / 负时长
    ui = 0
    while ui < len(units):
        if units[ui]["t0"] is not None:
            ui += 1
            continue
        uj = ui
        while uj < len(units) and units[uj]["t0"] is None:
            uj += 1
        left = next((units[k]["t1"] for k in range(ui - 1, -1, -1) if units[k]["t1"] is not None), None)
        right = next((units[k]["t0"] for k in range(uj, len(units)) if units[k]["t0"] is not None), None)
        cnt = uj - ui
        if left is None and right is None:
            left, right = 0.0, 0.6 * cnt
        elif left is None:
            left = max(0.0, right - 0.6 * cnt)
        elif right is None or right <= left:
            right = left + 0.6 * cnt
        step = (right - left) / cnt
        for k, idx in enumerate(range(ui, uj)):
            units[idx]["t0"] = left + k * step
            units[idx]["t1"] = left + (k + 1) * step
            units[idx]["estimated"] = True
        ui = uj

    # 能量 / 静音间隙
    with wave.open(wav_path, "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    DUR = len(x) / sr
    gaps, db, HOP, nfr = _silence_gaps(x, sr)

    # 边界吸附到静音间隙（每个单元各自记录起点 / 终点使用的静音间隙）
    before = [None] * len(units)  # 单元起点所用的静音间隙
    after = [None] * len(units)   # 单元终点所用的静音间隙
    problems = []
    for ui in range(1, len(units)):
        prev, cur = units[ui - 1], units[ui]
        pe, cs = prev["t1"], cur["t0"]
        if prev.get("estimated") or cur.get("estimated"):
            # 未匹配单元的时间是插值出来的，不做静音吸附
            after[ui - 1] = before[ui] = (pe, cs)
            continue
        if cs - pe > 1.2:
            # 跨度较大：中间可能有未纳入脚本的语音（如对话前的场景旁白）
            # 前后两段分别贴近自己的静音边界，把旁白排除在切片之外
            gl = [g for g in gaps if pe - 0.6 <= (g[0] + g[1]) / 2 <= pe + 0.1]
            gr = [g for g in gaps if cs - 0.6 <= (g[0] + g[1]) / 2 <= cs + 0.05]
            g_left = min(gl, key=lambda g: abs(g[0] - pe)) if gl else None
            g_right = min(gr, key=lambda g: abs(g[1] - cs)) if gr else None
            if g_left and g_right and g_left[1] <= g_right[0]:
                after[ui - 1] = g_left
                before[ui] = g_right
                continue
        mid = (pe + cs) / 2
        cand = [g for g in gaps if mid - 0.55 <= (g[0] + g[1]) / 2 <= mid + 0.55]
        if cand:
            g = min(cand, key=lambda g: abs((g[0] + g[1]) / 2 - mid))
            after[ui - 1] = before[ui] = g
            dist = abs((g[0] + g[1]) / 2 - mid)
            if dist > 0.3 or (pe > g[1] + 0.05) or (cs < g[0] - 0.05):
                problems.append((ui, f"边界偏差{dist:.2f}s", prev["ref"], cur["ref"],
                                 round(pe, 2), round(cs, 2), (round(g[0], 2), round(g[1], 2))))
        else:
            after[ui - 1] = before[ui] = (pe, cs)
            problems.append((ui, "无静音间隙", prev["ref"], cur["ref"], round(pe, 2), round(cs, 2)))

    for ui, u in enumerate(units):
        gb = before[ui] if before[ui] is not None else (0.0, 0.0)
        ga = after[ui] if after[ui] is not None else (DUR, DUR)
        lb, la = gb[1] - gb[0], ga[1] - ga[0]
        pad_s = 0.05 if lb < 0.02 else min(0.05, lb / 2)
        pad_e = 0.08 if la < 0.02 else min(0.08, la / 2)
        if ui == 0:
            start = 0.0
        else:
            start = max(0.0, gb[1] - pad_s)
        if ui == len(units) - 1:
            end = DUR
        else:
            end = min(DUR, ga[0] + pad_e)
        if end < start + 0.05:
            end = min(DUR, start + 0.05)
        u["start"] = round(start, 3)
        u["end"] = round(end, 3)
        u["dur"] = round(end - start, 3)
        u["edge_db"] = (round(float(db[max(0, int(start / HOP))]), 1),
                        round(float(db[min(nfr - 1, int(end / HOP) - 1)]), 1))
        u["gap_after"] = round(ga[1] - ga[0], 2)

    # 诊断
    print("\n[未完全匹配的单元]")
    for u in units:
        if u["matched"] < u["total"]:
            tag = "（时间插值）" if u.get("estimated") else ""
            print(f"  {u['ref']:8s} {u['matched']}/{u['total']}  {u['text'][:70]}{tag}")
    if not any(u["matched"] < u["total"] for u in units):
        print("  （无）")
    print("\n[边界问题]")
    for p in problems:
        print("  ", p)
    if not problems:
        print("  （无）")
    print("\n[各段时长概览]")
    for k in ("word", "phrase", "sentence", "dialogue", "ielts"):
        d = [u["dur"] for u in units if u["kind"] == k]
        if d:
            print(f"  {k:9s} n={len(d):2d} 总时长={sum(d):6.1f}s min={min(d):.2f} max={max(d):.2f}")

    return {"duration": DUR, "units": units}


def main():
    ap = argparse.ArgumentParser(description="课程文本 × Whisper 时间戳对齐")
    ap.add_argument("lesson", help="lesson.json")
    ap.add_argument("asr", help="words.json（transcribe.py 输出）")
    ap.add_argument("wav", help="16kHz 单声道 wav（用于静音检测）")
    ap.add_argument("-o", "--out", required=True, help="输出 clips.json")
    args = ap.parse_args()

    lesson = json.load(open(args.lesson, encoding="utf-8"))
    asr = json.load(open(args.asr, encoding="utf-8"))
    data = align_lesson(lesson, asr, args.wav)
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\nsaved", args.out)


if __name__ == "__main__":
    main()

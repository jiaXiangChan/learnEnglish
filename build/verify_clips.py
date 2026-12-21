"""回读校验：把每个切片音频重新识别，和原文比对，找出被截断/混入的片段。

用法：
    python build/verify_clips.py clips.json kitchen-16k.wav [model]
    model 默认 small.en；平均相似度参考值 ≥0.92 为通过（005 Kitchen 实测 0.998）。

需要：faster-whisper、numpy；wav 须为 16kHz 单声道 16-bit。
"""
from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
import wave


def norm(s: str) -> list[str]:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", s)


def verify(clips_json: str, wav_path: str, model_name: str = "small.en", threshold: float = 0.92) -> bool:
    import numpy as np
    from faster_whisper import WhisperModel

    units = json.load(open(clips_json, encoding="utf-8"))["units"]

    with wave.open(wav_path, "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=8)
    bad, rows = [], []
    for u in units:
        if u["kind"] not in ("word", "phrase", "sentence", "dialogue", "ielts"):
            continue
        seg = x[int(u["start"] * sr):int(u["end"] * sr)]
        segs, _ = model.transcribe(seg, language="en", beam_size=3, vad_filter=False, condition_on_previous_text=False)
        hyp = " ".join(s.text.strip() for s in segs).strip()
        ref = " ".join(u["tokens"])
        h = " ".join(norm(hyp))
        ratio = difflib.SequenceMatcher(None, ref, h).ratio()
        rows.append((u["ref"], ratio, ref, h))
        if ratio < threshold:
            bad.append((u["ref"], round(ratio, 2), ref, h))

    avg = sum(r[1] for r in rows) / len(rows) if rows else 0.0
    print(f"校验 {len(rows)} 段，平均相似度 {avg:.3f}")
    print(f"低于 {threshold:.2f} 的片段：{len(bad)}")
    for b in bad:
        print(f"  {b[0]:8s} {b[1]:.2f}  REF: {b[2]}\n                 HYP: {b[3]}")
    return avg >= threshold and not bad


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ok = verify(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "small.en")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

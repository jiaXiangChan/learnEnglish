"""切片编码：源音频 + clips.json → clips/<ref>.mp3（libmp3lame 64kbps，12ms 淡入淡出）。

用法：
    python build/audio.py 原声.mp3 clips.json -o dist/006/clips

需要：av（PyAV）、numpy。按源音频原采样率切 PCM，不做重采样。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import av
import numpy as np

CONTENT_KINDS = ("word", "phrase", "sentence", "dialogue", "ielts")
FADE_SEC = 0.012
BITRATE = 64000


def _decode_mono(path: str) -> tuple[np.ndarray, int]:
    """解码任意音频为单声道 float32 PCM，返回 (pcm, sample_rate)。"""
    container = av.open(path)
    stream = container.streams.audio[0]
    sr = stream.codec_context.sample_rate
    chunks = []
    for frame in container.decode(stream):
        arr = frame.to_ndarray()
        if arr.ndim == 2:  # (channels, samples) → 下混
            arr = arr.mean(axis=0)
        chunks.append(arr.astype(np.float32))
    container.close()
    return np.concatenate(chunks), sr


def encode_clip(pcm: np.ndarray, sr: int, start: float, end: float) -> bytes:
    """截取 [start, end) 并编码为 MP3 字节。"""
    s = int(round(start * sr))
    e = int(round(end * sr))
    sig = pcm[s:e].copy()
    n = int(FADE_SEC * sr)
    if len(sig) > 2 * n:
        sig[:n] *= np.linspace(0, 1, n, dtype=np.float32)
        sig[-n:] *= np.linspace(1, 0, n, dtype=np.float32)

    cc = av.CodecContext.create("libmp3lame", "w")
    cc.sample_rate = sr
    cc.layout = "mono"
    cc.format = "s16p"
    cc.bit_rate = BITRATE
    cc.open()

    out = bytearray()
    step = 1152
    for k in range(0, len(sig), step):
        chunk = sig[k:k + step]
        if len(chunk) < step:
            chunk = np.pad(chunk, (0, step - len(chunk)))
        arr = (np.clip(chunk, -1, 1) * 32767).astype(np.int16).reshape(1, -1)
        fr = av.AudioFrame.from_ndarray(arr, format="s16p", layout="mono")
        fr.sample_rate = sr
        fr.pts = k
        for p in cc.encode(fr):
            out.extend(bytes(p))
    for p in cc.encode(None):
        out.extend(bytes(p))
    return bytes(out)


def clip_units(units: list[dict]) -> list[dict]:
    """需要实际切出音频的单元：可点击的（单词/短语/句/对白/IELTS 句与题目）。"""
    return [u for u in units if u.get("clickable") or u["kind"] in CONTENT_KINDS]


def slice_audio(source_audio: str, clips_json: str, out_dir: str) -> list[str]:
    data = json.load(open(clips_json, encoding="utf-8"))
    units = clip_units(data["units"])

    pcm, sr = _decode_mono(source_audio)
    print(f"源音频 {len(pcm) / sr:.2f}s @ {sr}Hz，切 {len(units)} 段")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    keys, total = [], 0
    for u in units:
        mp3 = encode_clip(pcm, sr, u["start"], u["end"])
        (out / f"{u['ref']}.mp3").write_bytes(mp3)
        keys.append(u["ref"])
        total += len(mp3)
    print(f"编码 {len(keys)} 段，共 {total / 1024:.1f} KB")
    return keys


def main():
    ap = argparse.ArgumentParser(description="按 clips.json 切出独立 MP3 片段")
    ap.add_argument("source", help="源音频（mp3/m4a/wav）")
    ap.add_argument("clips", help="clips.json（align.py 输出）")
    ap.add_argument("-o", "--out-dir", required=True, help="输出目录，例如 dist/006/clips")
    args = ap.parse_args()
    slice_audio(args.source, args.clips, args.out_dir)


if __name__ == "__main__":
    main()

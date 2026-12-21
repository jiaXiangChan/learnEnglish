"""faster-whisper 转写：音频 → 词级时间戳 words.json。

用法：
    python build/transcribe.py kitchen-16k.wav words.json [model]
    model 默认 small.en，可用 large-v3-turbo 交叉验证。

需要：faster-whisper、numpy。输入 wav 须为 16kHz 单声道 16-bit。
"""
from __future__ import annotations

import json
import sys
import wave


def load_wav(path: str):
    import numpy as np

    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, \
            "需要 16kHz 单声道 16-bit 的 wav（用 afconvert 生成）"
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


def transcribe(wav_path: str, out_path: str, model_name: str = "small.en") -> dict:
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=8)
    audio = load_wav(wav_path)
    segments, info = model.transcribe(
        audio,
        language="en",
        beam_size=5,
        word_timestamps=True,
        vad_filter=False,
        condition_on_previous_text=False,
    )

    data = {"model": model_name, "duration": info.duration, "segments": []}
    for seg in segments:
        words = [{"w": w.word, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)}
                 for w in (seg.words or [])]
        data["segments"].append({
            "id": seg.id,
            "start": round(seg.start, 3),
            "end": round(seg.end, 3),
            "text": seg.text.strip(),
            "words": words,
        })
        print(f"[{seg.start:7.2f} → {seg.end:7.2f}] {seg.text.strip()}", flush=True)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("saved", out_path)
    return data


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    wav, out = sys.argv[1], sys.argv[2]
    model_name = sys.argv[3] if len(sys.argv) > 3 else "small.en"
    transcribe(wav, out, model_name)


if __name__ == "__main__":
    main()

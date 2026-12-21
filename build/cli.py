"""一键构建单课：lessons/<课目录> → dist/<id>/index.html + clips/*.mp3。

用法：
    python build/cli.py lessons/006-dining-room --id 006

流程：解析笔记 → afconvert 转 16k 单声道 wav → faster-whisper 词级时间戳
      → DP 对齐 + 静音吸附 → 切片编码 → 套模板渲染页面。
中间产物在 .cache/<id>/，最终产物在 dist/<id>/（只有它需要上传服务器）。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = Path(__file__).resolve().parent
sys.path.insert(0, str(BUILD))

AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".aac", ".flac")


def find_note(lesson_dir: Path) -> Path:
    preferred = lesson_dir / "note.md"
    if preferred.exists():
        return preferred
    mds = sorted(lesson_dir.glob("*.md"))
    if not mds:
        raise FileNotFoundError(f"{lesson_dir} 下没有 .md 笔记")
    return mds[0]


def find_audio(lesson_dir: Path) -> Path:
    for p in sorted(lesson_dir.iterdir()):
        if p.suffix.lower() in AUDIO_EXTS:
            return p
    raise FileNotFoundError(f"{lesson_dir} 下没有音频文件（支持 {'/'.join(AUDIO_EXTS)}）")


def check_deps():
    missing = [m for m in ("numpy", "av", "faster_whisper") if importlib.util.find_spec(m) is None]
    if missing:
        sys.exit(f"缺少 Python 依赖：{', '.join(missing)}。先执行：pip install -r build/requirements.txt")
    if not shutil.which("afconvert"):
        sys.exit("缺少 afconvert（macOS 自带，用于转 16k 单声道 wav）")


def to_wav16k(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(src), str(dst)]
    subprocess.run(cmd, check=True)
    print(f"wav: {dst} ({dst.stat().st_size / 1024 / 1024:.1f} MB)")


def main():
    ap = argparse.ArgumentParser(description="单课构建流水线")
    ap.add_argument("lesson_dir", help="课目录，例如 lessons/006-dining-room")
    ap.add_argument("--id", dest="lesson_id", help="输出目录名，默认取目录名前缀（006-dining-room → 006）")
    ap.add_argument("--model", default="small.en", help="whisper 模型，默认 small.en")
    ap.add_argument("--template", default=str(ROOT / "templates" / "lesson.html"))
    args = ap.parse_args()

    from parse_lesson import parse_lesson

    lesson_dir = Path(args.lesson_dir).resolve()
    if not lesson_dir.is_dir():
        sys.exit(f"课目录不存在：{lesson_dir}")
    lesson_id = args.lesson_id or lesson_dir.name.split("-")[0]
    note = find_note(lesson_dir)
    audio = find_audio(lesson_dir)

    cache = ROOT / ".cache" / lesson_id
    cache.mkdir(parents=True, exist_ok=True)
    dist_dir = ROOT / "dist" / lesson_id

    # 1. 解析笔记
    lesson_path = cache / "lesson.json"
    lesson = parse_lesson(note.read_text(encoding="utf-8"))
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[1/6] 解析 {note.name}: words={len(lesson['words'])} phrases={len(lesson['phrases'])} "
          f"sentences={len(lesson['story_sentences'])} dialogue={len(lesson['dialogue'])} ielts={len(lesson['ielts'])}")

    check_deps()

    # 2. 转 16k 单声道 wav
    wav_path = cache / f"{lesson_id}-16k.wav"
    to_wav16k(audio, wav_path)
    print("[2/6] 转 16k wav 完成")

    # 3. whisper 词级时间戳
    from transcribe import transcribe
    words_path = cache / "words.json"
    transcribe(str(wav_path), str(words_path), args.model)
    print("[3/6] 转写完成")

    # 4. DP 对齐 + 静音吸附
    from align import align_lesson
    asr = json.loads(words_path.read_text(encoding="utf-8"))
    clips = align_lesson(lesson, asr, str(wav_path))
    clips_path = cache / "clips.json"
    clips_path.write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[4/6] 对齐完成")

    # 5. 切片编码
    from audio import slice_audio
    clips_dir = dist_dir / "clips"
    if clips_dir.exists():
        shutil.rmtree(clips_dir)
    keys = slice_audio(str(audio), str(clips_path), str(clips_dir))
    print(f"[5/6] 切片 {len(keys)} 段 → {clips_dir}")

    # 6. 渲染页面
    from render import render_page
    out_html = dist_dir / "index.html"
    render_page(lesson, clips, args.template, str(out_html))
    print(f"[6/6] 页面完成：{out_html}")

    from render_index import render_index
    render_index(dist_dir.parent, ROOT / "templates" / "index.html")
    print(f"\n产物目录：{dist_dir}（把 dist 内容上传到静态站点根目录即可）")


if __name__ == "__main__":
    main()

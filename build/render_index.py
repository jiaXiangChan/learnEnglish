"""课程索引页：扫描 dist/<id>/index.html → dist/index.html。

用法：
    python build/render_index.py dist templates/index.html
"""
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

DATA_RE = re.compile(
    r'<script id="lesson-data" type="application/json">(.*?)</script>', re.S
)


def collect_lessons(dist_dir: Path) -> list[dict]:
    lessons = []
    for child in sorted(dist_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        page = child / "index.html"
        if not page.is_file():
            continue
        m = DATA_RE.search(page.read_text(encoding="utf-8"))
        if not m:
            continue
        data = json.loads(m.group(1))
        meta = data.get("meta", {})
        lessons.append({
            "id": child.name,
            "list_no": meta.get("list_no", 0),
            "title": meta.get("title", ""),
            "scene": meta.get("scene", ""),
            "scene_cn": meta.get("scene_cn", ""),
            "date": meta.get("date", ""),
            "category": meta.get("category", ""),
            "duration": meta.get("duration_text", ""),
            "words": len(data.get("words", [])),
            "phrases": len(data.get("phrases", [])),
            "paras": len(data.get("story", {}).get("paras", [])),
            "turns": len(data.get("dialogue", [])),
        })
    lessons.sort(key=lambda x: (x["list_no"], x["id"]))
    return lessons


def lesson_card(lesson: dict) -> str:
    no = f"{int(lesson['list_no'] or 0):03d}"
    scene = html.escape(lesson["scene"] or lesson["title"])
    scene_cn = html.escape(lesson["scene_cn"]) if lesson["scene_cn"] else ""
    tags = []
    if lesson["category"]:
        tags.append(f'<span class="chip">{html.escape(lesson["category"])}</span>')
    if lesson["duration"]:
        tags.append(f'<span class="chip">原声 {html.escape(lesson["duration"])}</span>')
    if lesson["date"]:
        tags.append(f'<span class="chip">{html.escape(lesson["date"])}</span>')
    return f'''
      <a class="lesson-card" href="./{html.escape(lesson["id"])}/" data-lesson-id="{html.escape(lesson["id"])}">
        <div class="lc-top">
          <span class="lc-no">LIST {no}</span>
          <span class="lc-status" data-status>开始学习</span>
        </div>
        <h2>{scene}{f'<span>{scene_cn}</span>' if scene_cn else ''}</h2>
        <div class="lc-tags">{''.join(tags)}</div>
        <div class="lc-stats">
          <span><b>{lesson["words"]}</b> 单词</span>
          <span><b>{lesson["phrases"]}</b> 短语</span>
          <span><b>{lesson["paras"]}</b> 段故事</span>
          <span><b>{lesson["turns"]}</b> 轮对话</span>
        </div>
        <div class="lc-foot">
          <span class="lc-flow">单词卡 → 短语卡 → 故事 → 对话</span>
          <span class="lc-go" aria-hidden="true">→</span>
        </div>
      </a>'''


def render_login(dist_dir: Path, template_path: Path) -> None:
    """登录页：纯静态模板，原样拷到 dist/login/index.html。"""
    if not template_path.is_file():
        return
    out_dir = dist_dir / "login"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "index.html"
    out.write_text(template_path.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"写入 {out}（登录页）")


def render_index(dist_dir: Path, template_path: Path) -> Path:
    lessons = collect_lessons(dist_dir)
    cards = "".join(lesson_card(l) for l in lessons)
    empty = '''
      <div class="empty">
        <div class="empty-mark">···</div>
        <h2>还没有构建好的课程</h2>
        <p>把课笔记与原声音频放进 <code>lessons/</code>，运行构建脚本后这里会自动出现课程卡片。</p>
      </div>''' if not lessons else ""
    tpl = template_path.read_text(encoding="utf-8")
    page = tpl.replace("__CARDS__", cards + empty).replace("__COUNT__", str(len(lessons)))
    out = dist_dir / "index.html"
    out.write_text(page, encoding="utf-8")
    print(f"写入 {out}（{len(lessons)} 门课程，{out.stat().st_size / 1024:.1f} KB）")
    render_login(dist_dir, template_path.parent / "login.html")
    return out


def main():
    ap = argparse.ArgumentParser(description="生成课程索引页")
    ap.add_argument("dist", nargs="?", default="dist", help="构建产物目录")
    ap.add_argument("template", nargs="?", default="templates/index.html", help="索引模板 HTML")
    args = ap.parse_args()
    render_index(Path(args.dist), Path(args.template))


if __name__ == "__main__":
    main()

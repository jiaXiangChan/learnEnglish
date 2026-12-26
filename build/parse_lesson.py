"""解析英语课笔记（Markdown）→ 结构化 lesson.json。

版式适配 Wayne「AI 英语课程引擎」每日课程（已在 005 Kitchen / 006 Dining Room 上验证）：
    ---
    list_no / scene / scene_cn / category / date
    ---
    # Part 1 · Vocabulary     三列表格：Word | IPA / Part of Speech | 中文
    # Part 2 · Phrases        表格：Phrase | 中文 [| Example]
    # Part 3 · Story          故事正文 + ## Story Translation · 故事翻译 译文
    # Part 4 · Dialogue       **Speaker:** 英文对白（可带 ### **English Dialogue** / ### **中文翻译**）
    ### **今日额外挑战 · IELTS Speaking**  题目 **...?** + 引号参考回答（可多题）

用法：
    python build/parse_lesson.py lessons/006-dining-room/note.md -o lesson.json
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def plain(s: str) -> str:
    """去掉 **加粗** / *斜体* 标记。"""
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\*(.+?)\*", r"\1", s)
    return s.strip()


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm, text[m.end():]


def parse_tables(text: str) -> list[list[list[str]]]:
    """提取所有 Markdown 表格（跳过表头与分隔行）。"""
    lines = text.splitlines()
    tables, i = [], 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|\s*$", lines[i + 1]):
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                j += 1
            tables.append(rows)
            i = j
        else:
            i += 1
    return tables


def split_sentences(text: str) -> list[str]:
    """按句切分并去掉 markdown 标记。"""
    text = plain(text)
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z"“])', text.strip())
    return [p.strip() for p in parts if p.strip()]


def _section(text: str, start: str, end: str | None, name: str) -> str:
    m = re.search(start, text, re.M)
    if not m:
        raise ValueError(f"笔记缺少段落：{name}（未匹配到 {start}）")
    rest = text[m.end():]
    if end is None:
        return rest
    m2 = re.search(end, rest, re.M)
    return rest[:m2.start()] if m2 else rest


def parse_words(part1: str) -> list[dict]:
    tables = parse_tables(part1)
    if not tables:
        raise ValueError("Part 1 没有找到单词表格")
    words = []
    for row in tables[0]:
        if len(row) < 3:
            continue
        word_cell, ipa_cell, zh = row[0], row[1], row[2]
        ipa = re.search(r"/[^/]+/", ipa_cell)
        pos = re.sub(r"/[^/]+/\s*·?\s*", "", ipa_cell).strip()
        words.append({
            "word": plain(word_cell),
            "ipa": ipa.group(0) if ipa else "",
            "pos": pos,
            "zh": zh,
        })
    return words


def parse_phrases(part2: str) -> list[dict]:
    tables = parse_tables(part2)
    if not tables:
        raise ValueError("Part 2 没有找到短语表格")
    phrases = []
    for row in tables[0]:
        if len(row) < 2:
            continue
        phrases.append({
            "phrase": plain(row[0]),
            "zh": row[1],
            "example": row[2] if len(row) > 2 else "",
        })
    return phrases


def parse_story(part3: str) -> tuple[str, list[str], list[str]]:
    # 故事正文：## **标题** 起，到「## Story Translation」之前
    m_tr = re.search(r"^##\s+Story Translation[^\n]*$", part3, re.M)
    story_zone = part3[:m_tr.start()] if m_tr else part3
    m_title = re.search(r"^##\s+\*\*(.+?)\*\*\s*$", story_zone, re.M)
    if not m_title:
        raise ValueError("Part 3 没有找到故事标题（## **Title**）")
    story_title = m_title.group(1).strip()
    story_paras = [
        ln.strip()
        for ln in story_zone[m_title.end():].splitlines()
        if ln.strip() and not ln.strip().startswith("---") and not ln.strip().startswith("#")
        and not re.match(r"^约\s*[\d,]+\s*words\b", ln.strip())  # 跳过「约 N words」元信息行
    ]

    # 译文：Story Translation 之后，到「### **Story 学习重点**」之前
    zh_paras: list[str] = []
    if m_tr:
        zh_zone = part3[m_tr.end():]
        m_end = re.search(r"^###\s+\*\*Story 学习重点\*\*", zh_zone, re.M)
        if m_end:
            zh_zone = zh_zone[:m_end.start()]
        zh_paras = [
            ln.strip()
            for ln in zh_zone.splitlines()
            if ln.strip() and not ln.lstrip().startswith("#") and ln.strip() != "---"
        ]
    return story_title, story_paras, zh_paras


def parse_dialogue(part4: str) -> list[dict]:
    m_en = re.search(r"^###\s+\*\*English Dialogue\*\*\s*$", part4, re.M)
    if m_en:
        part4 = part4[m_en.end():]
    # 中文翻译段：兼容 ### **中文翻译** 与 ## Dialogue Translation · 对话翻译 两种标题
    m_zh = (re.search(r"^###\s+\*\*中文翻译\*\*\s*$", part4, re.M)
            or re.search(r"^##\s+Dialogue Translation[^\n]*$", part4, re.M))
    zh_zone = ""
    if m_zh:
        zh_zone = part4[m_zh.end():]
        part4 = part4[:m_zh.start()]
        m_stop = re.search(r"^#{1,2}\s+", zh_zone, re.M)
        if m_stop:
            zh_zone = zh_zone[:m_stop.start()]

    dialogue = []
    for line in part4.splitlines():
        m = re.match(r"^\*\*([A-Za-z][A-Za-z .'’-]*):\*\*\s*(.+)$", line.strip())
        if not m:
            continue
        speaker = m.group(1).strip()
        if speaker.lower() == "scene":  # 舞台说明不是台词
            continue
        dialogue.append({"speaker": speaker, "text": m.group(2).strip()})

    # 可选的中文翻译：**名字：** 中文（兼容半角冒号）；按顺序配对同名说话人
    if zh_zone:
        zh_lines = []
        for line in zh_zone.splitlines():
            mz = re.match(r"^\*\*([^*]+?)[：:]\*\*\s*(.+)$", line.strip())
            if mz:
                name = mz.group(1).strip()
                if name.lower() in ("场景", "scene"):
                    continue
                zh_lines.append((name, mz.group(2).strip()))
        speakers = {d["speaker"].lower() for d in dialogue}
        zh_lines = [z for z in zh_lines if z[0].lower() in speakers]  # 只保留说话人台词，跳过导语/场景行
        for i, item in enumerate(dialogue):
            if i < len(zh_lines) and zh_lines[i][0].lower() == item["speaker"].lower():
                item["zh"] = zh_lines[i][1]
    return dialogue


def parse_ielts(text_after_heading: str) -> list[dict]:
    m_next = re.search(r"^###\s+\*\*", text_after_heading, re.M)
    zone = text_after_heading[:m_next.start()] if m_next else text_after_heading
    questions = list(re.finditer(r"^\*\*(?:Q\d+\.\s*)?(.+?\?)\*\*\s*$", zone, re.M))
    items = []
    for k, qm in enumerate(questions):
        seg_end = questions[k + 1].start() if k + 1 < len(questions) else len(zone)
        seg = zone[qm.end():seg_end]
        am = re.search(r'^"(.+)"\s*$', seg, re.M)
        if not am:
            continue
        answer = plain(am.group(1))
        items.append({
            "question": qm.group(1).strip(),
            "answer": answer,
            "sentences": split_sentences(answer),
        })
    return items


def parse_lesson(text: str) -> dict:
    fm, body = parse_frontmatter(text)

    part1 = _section(body, r"^#\s+Part 1[^\n]*$", r"^#\s+Part 2[^\n]*$", "Part 1 · Vocabulary")
    part2 = _section(body, r"^#\s+Part 2[^\n]*$", r"^#\s+Part 3[^\n]*$", "Part 2 · Phrases")
    part3 = _section(body, r"^#\s+Part 3[^\n]*$", r"^#\s+Part 4[^\n]*$", "Part 3 · Story")
    part4_with_tail = _section(body, r"^#\s+Part 4[^\n]*$", None, "Part 4 · Dialogue")

    m_ielts = re.search(r"^###\s+\*\*[^\n]*IELTS Speaking[^\n]*\*\*\s*$", part4_with_tail, re.M)
    part4 = part4_with_tail[:m_ielts.start()] if m_ielts else part4_with_tail
    ielts_zone = part4_with_tail[m_ielts.end():] if m_ielts else ""

    words = parse_words(part1)
    phrases = parse_phrases(part2)
    story_title, story_paras, zh_paras = parse_story(part3)
    dialogue = parse_dialogue(part4)
    ielts = parse_ielts(ielts_zone) if ielts_zone else []

    story_sentences = []
    for p in story_paras:
        story_sentences.extend(split_sentences(p))

    scene = fm.get("scene", "")
    scene_cn = fm.get("scene_cn", "")
    return {
        "title": f"{scene} {scene_cn}".strip(),
        "scene": scene,
        "scene_cn": scene_cn,
        "list_no": int(fm.get("list_no", 0) or 0),
        "date": fm.get("date", ""),
        "category": fm.get("category", ""),
        "words": words,
        "phrases": phrases,
        "story_title": story_title,
        "story_paras_html": story_paras,  # 保留 ** 标记，供渲染加粗与点读
        "story_sentences": story_sentences,
        "story_zh": zh_paras,
        "dialogue": dialogue,
        "ielts": ielts,
    }


def main():
    ap = argparse.ArgumentParser(description="课笔记 Markdown → lesson.json")
    ap.add_argument("note", help="课笔记 .md 路径")
    ap.add_argument("-o", "--out", required=True, help="输出 lesson.json")
    args = ap.parse_args()

    lesson = parse_lesson(Path(args.note).read_text(encoding="utf-8"))
    Path(args.out).write_text(json.dumps(lesson, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"words={len(lesson['words'])} phrases={len(lesson['phrases'])} "
          f"story_sentences={len(lesson['story_sentences'])} dialogue={len(lesson['dialogue'])} "
          f"ielts={len(lesson['ielts'])}")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()

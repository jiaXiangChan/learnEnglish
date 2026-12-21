"""渲染：lesson.json + clips.json + templates/lesson.html → dist/<id>/index.html。

音频不内嵌 base64，改为相对路径引用同目录的 clips/<ref>.mp3（按需加载）。

用法：
    python build/render.py lesson.json clips.json templates/lesson.html -o dist/006/index.html
"""
from __future__ import annotations

import argparse
import html
import json
import re
import string
from pathlib import Path

CONTENT_KINDS = ("word", "phrase", "sentence", "dialogue", "ielts")


def has_clip(u: dict) -> bool:
    """该单元是否会被音频步骤切出 mp3（与 audio.clip_units 保持一致）。"""
    return bool(u.get("clickable")) or u["kind"] in CONTENT_KINDS


def lookup_vocab_factory(words: list[dict]):
    vocab = {w["word"].lower(): f"w{i}" for i, w in enumerate(words)}

    def lookup(word: str):
        s = word.lower().strip().strip(string.punctuation + "’")
        if " " in s or "-" in s or not s:
            return None
        cands = [s]
        if s.endswith("s"):
            cands.append(s[:-1])
        if s.endswith("es"):
            cands.append(s[:-2])
        if s.endswith("ing"):
            cands += [s[:-3], s[:-3] + "e"]
        if s.endswith("ed"):
            cands += [s[:-2], s[:-1]]
        for c in cands:
            if c in vocab:
                return vocab[c]
        return None

    return lookup


def make_rich(lookup, zh_by_clip: dict[str, str]):
    """文本 → 富文本（**加粗**；加粗词命中词表时可点读并带中文释义）。"""
    def rich(text: str, link: bool = True) -> str:
        escaped = html.escape(text).replace("**", "\x00")
        out = []
        parts = escaped.split("\x00")
        for i, part in enumerate(parts):
            if i % 2 == 0:
                out.append(part)
            else:
                raw = html.unescape(part)
                clip = lookup(raw) if link else None
                if clip:
                    zh = html.escape(zh_by_clip.get(clip, ""))
                    out.append(
                        f'<b class="kw playable" data-clip="{clip}" '
                        f'data-zh="{zh}">{part}</b>'
                    )
                else:
                    out.append(f'<b class="kw">{part}</b>')
        return "".join(out)
    return rich


def split_sentences_raw(text: str) -> list[str]:
    """按句切分，保留 **加粗** 标记供 rich() 渲染。"""
    return [p.strip() for p in re.split(r'(?<=[.!?])\s+(?=[A-Z"“])', text.strip()) if p.strip()]


def align_story_zh(en_paras: list[str], zh_paras: list[str]) -> list[str]:
    """把中文译文段落对齐到英文段落数，供「一段一卡」故事卡使用。

    笔记里中英分段不一定一一对应（例如 005 中文把第一段拆成了两段）。
    这里按每段长度做连续分组 DP，使每组中文长度尽量贴合对应英文段落的长度比例。
    """
    n, m = len(en_paras), len(zh_paras)
    if m == 0:
        return [""] * n
    if n == 0:
        return []
    if m == n:
        return list(zh_paras)
    if m < n:
        # 中文段数少于英文：顺序对应，末尾留空
        return [zh_paras[i] if i < m else "" for i in range(n)]

    en_words = [
        max(1, len(re.findall(r"[A-Za-z0-9']+", re.sub(r"\*\*", "", p))))
        for p in en_paras
    ]
    zh_lens = [max(1, len(re.sub(r"\*\*|\s", "", z))) for z in zh_paras]
    ratio = sum(zh_lens) / sum(en_words)

    pre = [0]
    for x in zh_lens:
        pre.append(pre[-1] + x)

    inf = float("inf")
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    cut = [[0] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(i, m - (n - i) + 1):
            target = ratio * en_words[i - 1]
            best, best_k = inf, 0
            for k in range(i - 1, j):
                if dp[i - 1][k] == inf:
                    continue
                got = pre[j] - pre[k]
                cost = (got - target) ** 2 / (target + 1e-6)
                if dp[i - 1][k] + cost < best:
                    best, best_k = dp[i - 1][k] + cost, k
            dp[i][j] = best
            cut[i][j] = best_k

    groups: list[str] = []
    j = m
    for i in range(n, 0, -1):
        k = cut[i][j]
        groups.append("".join(zh_paras[k:j]))
        j = k
    return list(reversed(groups))


def build_page_data(lesson: dict, clips: dict, lesson_id: str = "") -> dict:
    units = clips["units"]
    unit_by_ref = {u["ref"]: u for u in units}
    clip_map = {u["ref"]: f"clips/{u['ref']}.mp3" for u in units if has_clip(u)}

    lookup = lookup_vocab_factory(lesson["words"])
    zh_by_clip = {f"w{i}": w["zh"] for i, w in enumerate(lesson["words"])}
    rich = make_rich(lookup, zh_by_clip)

    words = [{"k": f"w{i}", "word": w["word"], "ipa": w["ipa"], "pos": w["pos"], "zh": w["zh"]}
             for i, w in enumerate(lesson["words"])]
    phrases = [{"k": f"p{i}", "text": p["phrase"], "zh": p["zh"],
                "example": rich(p.get("example", "")) if p.get("example") else ""}
               for i, p in enumerate(lesson["phrases"])]

    story_paras, si = [], 0
    for raw_p in lesson["story_paras_html"]:
        para = []
        for s in split_sentences_raw(raw_p):
            key = f"s{si}"
            plain_s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
            assert unit_by_ref[key]["text"] == plain_s, (key, unit_by_ref[key]["text"], plain_s)
            para.append({"k": key, "html": rich(s)})
            si += 1
        story_paras.append(para)
    assert si == len(lesson["story_sentences"]), (si, len(lesson["story_sentences"]))

    zh_raw = align_story_zh(lesson["story_paras_html"], lesson["story_zh"])
    story_zh = [rich(z, link=False) for z in zh_raw]

    dialogue = []
    for i, d in enumerate(lesson["dialogue"]):
        key = f"d{i}"
        assert unit_by_ref[key]["text"] == re.sub(r"\*\*(.+?)\*\*", r"\1", d["text"]), key
        dialogue.append({
            "k": key,
            "who": d["speaker"],
            "html": rich(d["text"]),
            "zh": rich(d["zh"], link=False) if d.get("zh") else "",
        })

    ielts = []
    for qi, item in enumerate(lesson.get("ielts", [])):
        hkey = f"h_ielts{qi}"
        assert hkey in unit_by_ref, hkey
        sents = []
        for si2, s in enumerate(item["sentences"]):
            key = f"a{qi}_{si2}"
            assert unit_by_ref[key]["text"] == s, (key, s)
            sents.append({"k": key, "html": rich(s)})
        ielts.append({
            "k": hkey,
            "question_text": html.escape(item["question"]),
            "sents": sents,
        })

    dur = clips.get("duration", 0)
    meta = {
        "id": lesson_id,
        "list_no": lesson["list_no"],
        "title": lesson["title"],
        "scene": lesson.get("scene", ""),
        "scene_cn": lesson.get("scene_cn", ""),
        "date": lesson["date"],
        "category": lesson["category"],
        "duration_text": f"{int(dur // 60)}:{int(dur % 60):02d}",
    }
    return {
        "meta": meta,
        "clips": clip_map,
        "words": words,
        "phrases": phrases,
        "story": {"title": lesson["story_title"], "paras": story_paras},
        "story_zh": story_zh,
        "dialogue": dialogue,
        "ielts": ielts,
    }


def render_page(lesson: dict, clips: dict, template_path: str, out_path: str) -> Path:
    out = Path(out_path)
    data = build_page_data(lesson, clips, out.parent.name)
    tpl = Path(template_path).read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = tpl.replace("__DATA_JSON__", blob).replace("__TITLE__", html.escape(lesson["title"]))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"写入 {out}（{out.stat().st_size / 1024:.1f} KB，引用 {len(data['clips'])} 个切片）")
    return out


def main():
    ap = argparse.ArgumentParser(description="生成单课页面")
    ap.add_argument("lesson", help="lesson.json")
    ap.add_argument("clips", help="clips.json")
    ap.add_argument("template", help="模板 HTML，例如 templates/lesson.html")
    ap.add_argument("-o", "--out", required=True, help="输出 index.html 路径")
    args = ap.parse_args()

    lesson = json.load(open(args.lesson, encoding="utf-8"))
    clips = json.load(open(args.clips, encoding="utf-8"))
    render_page(lesson, clips, args.template, args.out)


if __name__ == "__main__":
    main()

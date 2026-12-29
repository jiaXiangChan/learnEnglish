# Study · 英语课学习页

把英语课笔记和原声音频，在本地构建成可在电脑与手机浏览器直接打开的响应式点读学习页。所有处理都在本地完成，产物是纯静态文件（索引页 + 每课 `index.html` + `clips/*.mp3`），可部署到任意静态托管或自己的服务器。

**在线演示**：<https://waynedo.ltd/learn/>

## 功能

- **四关学习流程**：`01 单词卡 → 02 短语卡 → 03 故事 → 04 对话`，过关解锁下一关；四关完成后展示可选的 **IELTS 加练区**（不锁关）
- **单词卡 / 短语卡**：翻面看中文释义（短语附例句），「熟悉了」推进、「还不熟」重排到队尾
- **故事按段读**：一段话一张卡片，点句子播整句，可「播放本段」或「连播整篇」，中英译文按段对齐并可开关
- **对话分角色**：逐轮点读，按说话人配色，支持连播与可选的中文译文开关
- **点读播放**：点击单词 / 短语 / 句子播放对应音频；支持 0.5× / 0.75× / 1.0× 语速
- **词汇抽屉**：随时查看本课单词与短语
- **学习进度**：按课程保存在本机 `localStorage`，刷新后回到当前关卡；索引页显示「学习中 / 已完成」
- **课程索引页**：构建时自动扫描 `dist/` 生成课程列表
- **移动端适配**：响应式布局；禁用双击缩放、保留双指放大，适配底部安全区
- **轻量音频**：按句切分为独立 MP3（64 kbps、12 ms 淡入淡出），按需加载，页面本身仅几十 KB

## 目录结构

```text
study/
├── lessons/                  # 课程源素材（按课存放，不入库）
│   └── 006-dining-room/
│       ├── note.md           # 课笔记（Part 1–4 + IELTS 版式）
│       ├── audio.mp3         # 原声音频（m4a / wav 亦可）
│       └── images/           # 可选配图
├── build/                    # 本地构建工具（Python）
│   ├── cli.py                # 一键流水线：lessons/006 → dist/006 + dist/index.html
│   ├── parse_lesson.py       # 笔记 → lesson.json
│   ├── transcribe.py         # faster-whisper 词级时间戳 → words.json
│   ├── align.py              # 文本 × 时间戳 DP 对齐 + 静音吸附 → clips.json
│   ├── audio.py              # 按时间轴切独立 MP3
│   ├── render.py             # 套模板生成单课页 index.html（音频走相对路径）
│   ├── render_index.py       # 扫描 dist/ 生成课程索引页
│   ├── verify_clips.py       # 切片回读校验
│   ├── verify.cjs            # 无头浏览器交互检查
│   └── requirements.txt      # numpy / av / faster-whisper
├── templates/
│   ├── lesson.html           # 单课页模板（四关学习页，响应式）
│   └── index.html            # 课程索引页模板
├── dist/                     # 构建产物（gitignore）
└── README.md
```

## 快速开始

```bash
# 仅首次安装依赖；服务器无需 Python 环境
pip install -r build/requirements.txt

# 放入课程素材：lessons/006-dining-room/（note.md + audio.mp3）
python build/cli.py lessons/006-dining-room --id 006
```

构建产物在 `dist/006/`（`index.html` + `clips/*.mp3`）与 `dist/index.html`（课程索引页），把 `dist/` 里的内容放到静态站点的对应路径下即可访问。

**环境要求**

- Python 3.9+
- macOS 自带 `afconvert`（用于转 16k 单声道 wav；其他系统可替换为 ffmpeg）
- `build/requirements.txt` 中的依赖：`faster-whisper`、`av`、`numpy`

## 构建流程

`cli.py` 依次执行六步，中间产物在 `.cache/<id>/`：

1. **解析笔记**：`note.md` → 结构化 `lesson.json`（词 / 短语 / 故事 / 对白 / IELTS，支持多道 IELTS）
2. **转码**：原声音频 → 16 kHz 单声道 wav
3. **转写**：faster-whisper 生成词级时间戳（默认 `small.en`）
4. **对齐**：脚本文本与转写 token 流做全局 DP 对齐，再做静音吸附，得到每个单元的起止时间
5. **切片**：按时间轴切出独立 `clips/<ref>.mp3`
6. **渲染**：套用 `templates/lesson.html` 生成单课页，并重新生成 `dist/index.html` 索引页

**单步脚本**（需要单独重跑某一步时使用，各脚本 `-h` 可看参数）：

| 脚本 | 输入 → 输出 |
|---|---|
| `parse_lesson.py note.md -o lesson.json` | 笔记 → 结构化课程数据 |
| `transcribe.py wav words.json [model]` | 16k wav → 词级时间戳 |
| `align.py lesson.json words.json wav -o clips.json` | 对齐每个单元的起止时间 |
| `audio.py audio.mp3 clips.json -o dist/006/clips` | 切出独立 `clips/<ref>.mp3` |
| `render.py lesson.json clips.json templates/lesson.html -o dist/006/index.html` | 生成单课页 |
| `render_index.py dist templates/index.html` | 生成课程索引页 |

**校验**

```bash
node build/verify.cjs dist/006/index.html --index dist/index.html
python build/verify_clips.py .cache/006/clips.json .cache/006/006-16k.wav
```

## 设计说明

- **配色**：浅色纸感——纸底 `#F7F5F0`、浅紫卡片 `#EFEDFB`、主色深空紫 `#3C3489`、强调暖金 `#EF9F27`、正文 `#1C1B2A`。
- **移动端**：`viewport-fit=cover` + `touch-action: manipulation`，避免双击误触放大；正文用相对路径加载音频；底部抽屉适配安全区。
- **数据驱动**：页面标题、日期、模块计数、IELTS 题数、对话角色配色均由课程数据生成；没有 IELTS 时加练区不渲染。
- **进度持久化**：`localStorage` 键 `wayne-study:v1:<lesson_id>`，仅存本机浏览器。

## 当前状态与计划

- [x] 构建管线（解析 → 转写 → 对齐 → 切片 → 渲染）与校验脚本
- [x] 响应式单课页模板与点读播放引擎
- [x] 分阶段学习交互（单词卡 → 短语卡 → 故事 → 对话）与 IELTS 加练区
- [x] 课程索引页
- [ ] 复习曲线（间隔重复）

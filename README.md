# JP LN OCR EPUB Skill

这是一个面向 **竖排日文轻小说扫图** 的 Codex / OpenClaw skill。

目标不是“一键直接出 EPUB”，而是按更适合校对的顺序处理：

```text
扫图文件夹
-> PaddleOCR
-> 竖排阅读顺序恢复
-> OCR Word 审阅
-> DeepSeek 翻译
-> 翻译 Word 审阅
-> 最后制作 EPUB
```

也就是说，EPUB 是最后的包装步骤。OCR 和翻译没有审完之前，不建议直接生成 EPUB。

## 第一次使用

### 1. 安装依赖

Windows + NVIDIA GPU + CUDA 13.0：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1 -Mode gpu-cu130
```

没有 GPU，或 GPU 环境装不起来时：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1 -Mode cpu
```

如果你的 Python 不在 PATH，可以显式指定：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1 `
  -Mode gpu-cu130 `
  -PythonPath "C:/Path/To/python.exe"
```

安装脚本会自动：

- 创建 `.venv`
- 安装 PaddlePaddle / PaddleOCR
- 安装 Word 导出依赖 `python-docx`
- 安装 `Pillow`、`PyYAML`
- 默认使用清华 PyPI 镜像
- 检查 PaddleOCR 环境

默认会把运行环境和缓存都放在 skill 目录下：

```text
.venv/              Python 虚拟环境
.cache/wheels/      Paddle wheel 下载缓存
.cache/paddle/      Paddle 缓存
.cache/paddleocr/   PaddleOCR 缓存
.cache/paddlex/     PaddleX/官方 OCR 模型缓存
.cache/pip/         pip 缓存
```

Codex 和 OpenClaw 在同一台机器上使用时，建议都调用同一个解释器：

```text
.\.venv\Scripts\python.exe
```

这样不需要分别安装两套 PaddleOCR 环境。清理时删除 `.venv/` 和 `.cache/` 即可。

### 2. 复制配置文件

不要直接改 `assets/config.example.yaml`。请复制一份到仓库根目录：

```powershell
Copy-Item assets\config.example.yaml config.yaml
```

然后编辑：

```text
config.yaml
```

`config.yaml` 已经在 `.gitignore` 里，不会被提交到 GitHub。

## 必须配置哪些内容

打开 `config.yaml`，通常只需要先改这几块。

### 输入目录

```yaml
input:
  path: "C:/Users/Katiros/Desktop/EPUB/創約12/扫图"
```

这里填整本轻小说图片所在文件夹。

### 输出目录

```yaml
output:
  dir: "G:/code/novel-output/souyaku12"
```

所有 OCR、Word、日志、术语表都会输出到这里。

### OCR 设备

GPU：

```yaml
ocr:
  device: gpu
```

CPU：

```yaml
ocr:
  device: cpu
```

### DeepSeek API

配置文件默认读取环境变量：

```yaml
translation:
  api_key_env: DEEPSEEK_API_KEY
```

使用前设置：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

如果只是 OCR 和 Word 审阅，暂时不需要配置 DeepSeek。

### EPUB 模板

EPUB 阶段还在后面。以后要做 EPUB 时再填：

```yaml
epub:
  template: "C:/path/to/template.epub"
```

## 推荐运行顺序

下面假设你已经复制并编辑了 `config.yaml`。

### 1. 扫描图片目录

```powershell
.\.venv\Scripts\python.exe scripts\book_pipeline.py scan --config config.yaml
```

会生成：

```text
输出目录/00_manifest/manifest.json
```

它记录每张图片的顺序、页面类型、OCR 状态等。

### 2. OCR 指定页码范围

例如只跑第 12 到 60 页：

```powershell
.\.venv\Scripts\python.exe scripts\ocr_paddle_book.py --config config.yaml --start-page 12 --end-page 60
```

会生成：

```text
02_ocr_raw/      OCR 紧凑 JSON
02_ocr_raw/ruby_candidates/  每页被剥离的振假名候选
03_ordered_jp/   剥离疑似振假名后、竖排排序后的每页日文
logs/quality_report.md
logs/ruby_candidates.csv
logs/ruby_candidates_grouped.csv
```

默认会把“小字号、纯假名、贴近正文列”的 OCR 框从正文流里剥离，避免振假名进入后续翻译。被剥离的内容不会丢失，会写入 `logs/ruby_candidates.csv` 和 `02_ocr_raw/ruby_candidates/` 供追溯；人工审阅时优先看 `logs/ruby_candidates_grouped.csv`，它会把相邻的 OCR 小框合并成更接近“一个词的振假名”的记录。如果你需要保留原始振假名进入 `03_ordered_jp/`，运行 OCR 时加 `--keep-ruby-candidates`。

### 2.5. 自动重识别低质量页

如果一页置信度低，或者相对于附近正文页识别出的字符数明显偏少，不能只把它列入报告后继续翻译。运行：

```powershell
.\.venv\Scripts\python.exe scripts\retry_low_confidence_ocr.py `
  --config config.yaml `
  --output-dir 输出目录
```

脚本会对可疑页生成放大增强、灰度锐化、二值化版本，分别重跑 OCR，并选择恢复正文最完整的一份写回正式 OCR 输出。它会生成：

```text
01_preprocessed/ocr_retry/       重识别用增强图像
02_ocr_raw/retry/                各增强方案的 OCR JSON
logs/ocr_retry_report.md         中文重识别摘要
logs/ocr_retry_report.csv        前后字符数与置信度明细
```

凡是首次 OCR 低于置信度阈值的页面，重跑后即使字数和置信度提高，也会先标为 `ocr_blocking_review=true`。原因很简单：补回字数并不能保证漏字已经消失。生成审阅包后，你在 `08_review/ocr_retry_report.csv` 中检查这些页；确认可用的行在 `decision` 列填写 `accept`，然后运行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step apply-ocr-review `
  -OutputDir 输出目录
```

这个入口会同时刷新 `08_review/` 和 `AGENT_CHECKLIST.md`。没有被确认放行的 `blocking_review` 页面，不能直接送入翻译。仅因为字数偏少、但置信度本身正常的页面会标为 `length_review`，建议抽看原图，但不会自动硬阻断。

### 3. 清洗 OCR 并抽取术语候选

把下面命令里的 `输出目录` 换成你 `config.yaml` 里的 `output.dir`。

```powershell
.\.venv\Scripts\python.exe scripts\clean_ocr_japanese.py `
  --input-dir 输出目录\03_ordered_jp `
  --output-dir 输出目录\04_cleaned_jp `
  --glossary-csv 输出目录\05_glossary\glossary_candidates.csv `
  --warnings-md 输出目录\logs\cleanup_warnings.md
```

会生成：

```text
04_cleaned_jp/                         清洗后的日文
05_glossary/glossary_candidates.csv     术语候选
logs/cleanup_warnings.md                疑似 ruby 混入/异常行警告
logs/ruby_inline_review.csv             clean 阶段从正文内剥离的振假名记录
```

clean 阶段还会做一层保守兜底：遇到 `上かみ条じょう当とう麻ま` 这类“假名夹在汉字之间”的 OCR 结果，会把假名剥离成 `上条当麻`，并把原文、清洗后文本、剥离内容写入 `logs/ruby_inline_review.csv`。这份文件是复核用的；翻译默认使用清洗后的正文。

### 4. 校正 OCR 日文

PaddleOCR 对竖排小说常见的问题是漏掉促音 `っ`、长音 `ー` 和句号。清洗后建议再跑一层保守校正：

```powershell
.\.venv\Scripts\python.exe scripts\correct_ocr_japanese.py `
  --input 输出目录\04_cleaned_jp `
  --output-dir 输出目录\04_corrected_jp `
  --report 输出目录\logs\ocr_corrections.csv
```

会生成：

```text
04_corrected_jp/                         校正后的日文，翻译前优先使用
logs/ocr_corrections_applied.csv         已自动应用的校正
logs/ocr_corrections_review.csv          只提示人工复核的候选
```

例如 `出られなかた` 会校正为 `出られなかった。`，`アレイスタ=クロウリ` 会校正为 `アレイスター=クロウリー`。不确定的标点和长音不会强行全改，只会进入 review 表。

### 5. 检测章节边界

```powershell
.\.venv\Scripts\python.exe scripts\detect_chapters.py `
  --input-dir 输出目录\04_corrected_jp `
  --output 输出目录\00_manifest\chapter_boundaries.json
```

用于判断：

```text
第一章从哪一页开始
第二章从哪一页开始
某章应该包含哪些页
```

### 4.5. 从 wiki 预填术语候选

如果目标作品有 wiki，可以先用 OCR 抽出的术语候选去 wiki 搜索，减少人工确认量。默认脚本指向《魔法禁书目录》灰机 wiki 的 MediaWiki API：

```powershell
.\.venv\Scripts\python.exe scripts\import_wiki_glossary.py `
  --terms-csv 输出目录\05_glossary\glossary_candidates.csv `
  --output 输出目录\05_glossary\wiki_glossary_candidates.csv
```

生成的 `wiki_glossary_candidates.csv` 仍然需要人工确认，不会直接覆盖你的术语表。

如果 wiki API 返回 `403 Forbidden`，可以在浏览器里手动整理/导出一份 CSV，再用：

```powershell
.\.venv\Scripts\python.exe scripts\import_wiki_glossary.py `
  --manual-csv 手动整理的wiki术语.csv `
  --output 输出目录\05_glossary\wiki_glossary_candidates.csv
```

手动 CSV 至少包含这些列之一即可：

```text
source,reading,zh
```

或：

```text
日文,假名,中文
```

如果连 CSV 都懒得整理，也可以把浏览器里能打开的 wiki 页面复制到一个文本文件，例如：

```text
G:/code/wiki_seed/toaru_terms.txt
```

然后离线导入：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step import-wiki-glossary `
  -OutputDir 输出目录 `
  -ManualWikiText G:/code/wiki_seed/toaru_terms.txt
```

`--manual-text` 支持几种松散格式：

```text
日文名：上条当麻
假名：かみじょうとうま
中文名：上条当麻

アリス＝アナザーバイブル	爱丽丝＝另一圣经
ネフテュス => 奈芙蒂斯
```

这条路线会自动使用离线模式，不走灰机 wiki API，所以不会被 Cloudflare 的自动化拦截影响。导入结果仍然是 `pending_review`，需要你最后确认。

### 4.6. 生成初版术语表

不需要从空白表开始手填。可以让 skill 先把 OCR 候选、wiki 候选、已有术语表合并成一份初版：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step draft-glossary `
  -OutputDir 输出目录
```

会生成：

```text
05_glossary/glossary_draft.csv
```

如果你有以前翻译组整理过的术语表，可以作为种子表传进去：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step draft-glossary `
  -OutputDir 输出目录 `
  -SeedGlossary G:/code/wiki_seed/confirmed_terms.csv
```

如果你已经配置了 `DEEPSEEK_API_KEY`，也可以让 DeepSeek 给缺译名的项目生成草案：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step draft-glossary `
  -OutputDir 输出目录 `
  -UseDeepSeekGlossaryDraft
```

生成规则：

- wiki/种子表匹配到的译名会优先填入。
- 纯汉字人名/术语会先按中文汉字原样填入，标记为 `draft`。
- 片假名、外来语、复杂专名如果没有来源，会保留为 `pending_review`；开启 DeepSeek 后会尝试补草案。
- 自动生成的内容不会标记为 `confirmed`，需要你复核后手动确认。

如果你从 wiki 手动复制的是这种 Markdown 结构：

```text
初出：...
原文：上条かみじょう当麻とうま
译文：上条当麻
类型：人名
```

可以先整理成 CSV：

```powershell
.\.venv\Scripts\python.exe scripts\import_manual_terms_md.py `
  --input G:/code/wiki_seed/术语表.MD `
  --output G:/code/wiki_seed/toaru_terms_cleaned.csv `
  --review-md G:/code/wiki_seed/toaru_terms_review.md `
  --uncertain-csv G:/code/wiki_seed/toaru_terms_uncertain_ruby.csv `
  --auto-ruby-csv G:/code/wiki_seed/toaru_terms_auto_ruby_review.csv
```

脚本会把疑似振假名混入的原文清洗出来，例如：

```text
Sプロセッサ社脳神経応用分析ぶんせき所
-> Sプロセッサ社脳神経応用分析所
reading: ぶんせき
```

`使い魔` 这种一个假名夹在汉字中的普通词形会保留，不会自动删除。

如果脚本无法判断某段平假名是不是振假名，会保留原文，并把这一行写入：

```text
toaru_terms_uncertain_ruby.csv
```

你只需要在这份表里手动填：

```text
correct_source     清洗后的正确原文
correct_reading    被剥离出来的读音
correct_ruby_mode  normal / special / none / uncertain
correct_rich_source 需要保留 ruby 时填写，例如 <ruby>妨げる者<rt>サタン</rt></ruby>
correct_rich_zh     中文 ruby，例如 <ruby>妨碍者<rt>撒旦</rt></ruby>
```

例如：

```text
raw_source: 光ひかりの処刑しょけい
correct_source: 光の処刑
correct_reading: ひかり しょけい
correct_ruby_mode: normal
```

留空表示这不是振假名，保持原文。

即使脚本认为可以确定并自动剥离，也会把这些条目写入：

```text
toaru_terms_auto_ruby_review.csv
```

这份表用于审计自动清洗结果，重点看：

```text
raw_source        原始 wiki 术语
cleaned_source    自动清洗后的术语
reading           被剥离出的读音
ruby_mode         normal 表示普通读音，special 表示义训/特殊读音
rich_source       机器保留用 ruby HTML
rich_zh           中文 ruby HTML，普通读音默认留空
needs_review      默认 yes
```

如果你发现某条自动清洗错了，就以 `raw_source` 或你手动填写的版本为准，不要把那条当作 confirmed。

审完之后，用下面的脚本把复核结果合并成最终术语表：

```powershell
.\.venv\Scripts\python.exe scripts\apply_glossary_review.py `
  --cleaned G:/code/wiki_seed/toaru_terms_cleaned.csv `
  --uncertain-csv G:/code/wiki_seed/toaru_terms_uncertain_ruby.csv `
  --auto-ruby-csv G:/code/wiki_seed/toaru_terms_auto_ruby_review.csv `
  --auto-special-lines 79,80,138 `
  --output G:/code/wiki_seed/toaru_terms_final.csv
```

其中 `--auto-special-lines` 填的是 `toaru_terms_auto_ruby_review.csv` 里你确认应改为 `special` 的行号。

如果你审完 `toaru_terms_possible_special.csv`，用下面的脚本把“中文夹英文、疑似 special ruby”的复核结果回写到一份新表。它不会覆盖原来的 `toaru_terms_final.csv`：

```powershell
.\.venv\Scripts\python.exe scripts\apply_possible_special.py `
  --base G:/code/wiki_seed/toaru_terms_final.csv `
  --possible-special G:/code/wiki_seed/toaru_terms_possible_special.csv `
  --output G:/code/wiki_seed/toaru_terms_final.special.csv `
  --applied-report G:/code/wiki_seed/toaru_terms_possible_special_applied.csv
```

回写规则：

- 如果有 `review/decision/apply/use/confirm/确认/处理/是否回写` 这类列，填 `yes/apply/special/ok/是/应用` 会强制回写，填 `no/skip/ignore/否/跳过` 会跳过。
- 如果没有明确标记，`confidence=high` 和 `confidence=medium` 都默认回写；不想回写的行请填 `no/skip/ignore/否/跳过`。
- 回写时会使用你改过的 `suggested_source`、`suggested_reading`、`suggested_rich_source`、`suggested_rich_zh`。
- `toaru_terms_possible_special_applied.csv` 是本次真正回写的清单，方便你二次检查。

如果要从复核后的 final 表生成 DeepSeek 翻译用术语表：

```powershell
.\.venv\Scripts\python.exe scripts\build_translation_glossary.py `
  --input G:/code/wiki_seed/toaru_terms_final.special.csv `
  --output G:/code/wiki_seed/toaru_terms_for_translation.special.txt `
  --rejected-csv G:/code/wiki_seed/toaru_terms_for_translation.special_rejected.csv `
  --allow-reviewed-draft
```

`ruby_mode=special` 且带 `rich_source/rich_zh` 的条目会以 ruby HTML 形式进入翻译用术语表。

整理后的主表 `toaru_terms_cleaned.csv` 也会包含：

```text
ruby_mode=none       没有振假名
ruby_mode=normal     普通读音，默认不进入中文正文
ruby_mode=special    义训/特殊读音，后续 EPUB 可保留 ruby
ruby_mode=uncertain  不确定，等人工判断
rich_source          原文 ruby HTML，例如 <ruby>上条当麻<rt>かみじょう とうま</rt></ruby>
rich_zh              中文 ruby HTML；普通读音默认空，特殊读音可手动填
```

### 4.7. 生成翻译用术语表

正式翻译不要直接使用 `glossary_candidates.csv` 或整份 `glossary_draft.csv`。先生成过滤后的翻译用术语表：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step build-translation-glossary `
  -OutputDir 输出目录
```

会生成：

```text
05_glossary/glossary_for_translation.txt
05_glossary/glossary_for_translation_rejected.csv
```

默认规则：

- `confirmed` 一定进入翻译用术语表。
- `draft` 只有中高置信度才进入。
- `pending_review`、`remove`、`rejected` 不进入。
- 疑似 OCR 碎片、过短、过长、含空白或边界标点的条目不进入。
- 默认排除超过 28 个字符的 source，减少多个词粘在一起的 OCR 长串进入 prompt。
- 默认会检查 `アリス`、`アンナ`、`コロンゾン`、`上条` 这类常见独立专名是否被粘到前一个词后面；疑似粘连的条目不进入。

`glossary_for_translation.txt` 的格式是：

```text
一方通行 → 一方通行
アリス＝アナザーバイブル → 爱丽丝＝异典
```

DeepSeek 会把它当译名参考，不是字符串替换。翻译 prompt 会提醒模型：如果某条术语明显不是当前上下文里的独立词，就忽略。

翻译时优先把这份文件传给 `--glossary`：

```powershell
.\.venv\Scripts\python.exe scripts\deepseek_translate.py `
  --input 输出目录\04_corrected_jp\chapter_01.jp.md `
  --output 输出目录\06_translated_zh\chapter_01.zh.md `
  --glossary 输出目录\05_glossary\glossary_for_translation.txt
```
#### 整本书分块翻译与自动审计

整本书不要逐章手动调用单文件脚本，优先使用统一入口：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step translate `
  -OutputDir 输出目录
```

该步骤使用 `04_corrected_jp/chapter_*.jp.md`，逐块翻译到 `06_translated_zh/chunks/`，并自动生成：

```text
08_review/translation_chunk_audit.csv
08_review/translation_chunk_audit.md
08_review/agent_self_review.md
```

每个 chunk 只注入正文实际命中的术语，避免把整本大词表全部塞进提示词。缓存会记录源文、模型、提示词版本和术语指纹；源文或有效术语变化后会重新翻译。输出若出现整段日文残留、明显漏译、异常长度或模型说明文字，会自动重试且不会覆盖已有合格结果。

审计结果含义：

- `pass`：未发现自动规则异常。
- `warn`：仅有页码注释数量变化等追溯警告，不阻断后续审阅。
- `review`：存在 OCR 疑问，需要模型复核。
- `fail`：存在漏译、日文残留、异常长度或模型套话，禁止进入 Word/EPUB。

自动复核异常块：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step review-translation `
  -OutputDir 输出目录
```

仅重跑确定的硬错误时，加 `-OnlyHardTranslationFailures`。复核入口会依次执行模型复核、清除聊天式前后缀、重新组装章节、分块审计和总自检。

### 5. 生成中文输出说明

```powershell
.\.venv\Scripts\python.exe scripts\write_output_readme.py --output-dir 输出目录
```

会生成：

```text
README_OUTPUTS.md
```

这份文件是中文的，会解释输出目录里每个文件夹的作用。

### 6. 导出 Word 审阅文件

示例：

```powershell
.\.venv\Scripts\python.exe scripts\export_docx_chapter.py `
  --title "第一章 白与黑的景色中" `
  --jp 输出目录\04_corrected_jp\chapter_01.jp.md `
  --zh 输出目录\06_translated_zh\chapter_01.zh.md `
  --output-dir 输出目录\chapters `
  --prefix ch001
```

会生成：

```text
chapters/ch001_ocr.docx
chapters/ch001_zh.docx
chapters/ch001_bilingual.docx
```

如果还没有中文译文，可以先只导出 OCR Word，用来校对日文。

### 6.1. 生成中日逐句对译 Word

逐句版采用“日文一句（或一个跨行句组）→ 中文对应句 → 下一组”的顺序，结构参考人工样稿。它不会重新翻译正文：DeepSeek Pro 只负责返回现有日文单元与现有中文单元的编号映射，本地脚本验证编号完整性后回填原文，并生成 Word。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step sentence-bilingual `
  -OutputDir 输出目录
```

输出包括：

```text
07_bilingual/sentence_alignment/                    逐 chunk 对齐缓存与报告
chapters/ch001_sentence_bilingual.docx              每章逐句对译稿
chapters/创约13_中日逐句对译.docx                    六章合并稿
```

若总摘要报告某个块对齐失败，可只修复该块，再重新执行 `sentence-bilingual`。修复器会用 DeepSeek 做较小范围的语义边界判断，并在一侧只剩一个单元时使用唯一合法的确定性映射：

```powershell
.\.venv\Scripts\python.exe scripts\repair_bilingual_alignment.py `
  --output-dir "D:\book_output" --chapter 3 --chunk 2 --retries 1
```

普通 ruby 会作为 Word 上方注音写入 OOXML；语义型 ruby 也会保留“正文 + 上方释义”的结构。对齐默认使用 `deepseek-v4-pro`，大段语义判断不由 Codex 重复处理。

### 7. 生成“人工复核中心”

```powershell
.\.venv\Scripts\python.exe scripts\build_review_pack.py --output-dir 输出目录
```

会生成：

```text
RELEASE_CONTENTS.html
RELEASE_CONTENTS.json
08_review/
  index.html
  ocr_retry_report.html
  translation_chunk_audit.html
  agent_self_review.html
  README_REVIEW.md
  low_confidence_pages.md
  cleanup_warnings.md
  glossary_candidates.csv
  chapter_boundaries_review.md
  docx_review_index.md
```

之后人工审阅时，优先打开：

```text
08_review/index.html
（无法打开 HTML 时再看 README_REVIEW.md）
```

### 8. 一键生成第一章 OCR 审阅包

如果是让 OpenClaw 或其他 agent 调用，优先使用这个封装步骤，避免它只跑一半流程：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step first-chapter-review `
  -Config config.yaml `
  -OutputDir 输出目录 `
  -StartPage 12 `
  -EndPage 60 `
  -Chapter 1
```

这个步骤会自动执行：

```text
scan -> OCR -> retry-ocr -> clean -> correct-ocr -> detect-chapters -> draft glossary -> translation glossary -> merge chapter -> export DOCX -> README_OUTPUTS -> 08_review -> cleanup
```

它默认只生成 OCR 审阅稿，不会调用 DeepSeek 翻译，也不会制作 EPUB。

### 9. 清理临时缓存

普通运行结束后可以执行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step cleanup `
  -OutputDir 输出目录
```

会清理：

- 输出目录里的 `temp/`、`tmp/`、`__pycache__/`、`.tmp` 文件
- skill 目录下 `.cache/paddlex/temp`
- PaddleX 模型目录里残留的 `._____temp`
- `scripts/__pycache__`

不会清理：

- `02_ocr_raw/`
- `03_ordered_jp/`
- `04_cleaned_jp/`
- `05_glossary/`
- `08_review/`
- `chapters/`
- `.venv/`
- 已下载的 OCR 模型

如果你想连 `.venv` 里的 Python 编译缓存也清掉，可以加：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step cleanup `
  -OutputDir 输出目录 `
  -IncludeVenvPycache
```

这会释放一些空间，但下次启动 Python 包时可能会稍慢。

### 10. Agent 自审查清单

如果用 OpenClaw/Codex 跑流程，结束前让它生成自审查清单：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_windows.ps1 `
  -Step agent-checklist `
  -OutputDir 输出目录
```

会生成：

```text
AGENT_CHECKLIST.md
AGENT_CHECKLIST.json
```

它会检查 `08_review/README_REVIEW.md`、`README_OUTPUTS.md`、`quality_report.md`、`glossary_for_translation.txt`、Word 审阅文件等是否存在或为空。OpenClaw 结束任务前应该先看这份清单，不能在 review 文件缺失时声称已经完成。

## 输出目录怎么看

默认会按阶段放文件：

```text
00_manifest/       页序、章节边界、处理状态
02_ocr_raw/        PaddleOCR 紧凑 JSON
03_ordered_jp/     按竖排顺序恢复后的每页日文
04_cleaned_jp/     清洗后的日文和章节合并稿
04_corrected_jp/   修正促音、长音、固定名后的日文，翻译优先使用
05_glossary/       术语候选/术语表
06_translated_zh/  中文译文
08_review/         人工复核中心
chapters/          Word 审阅文件
logs/              质量报告和警告
```

普通审阅时，优先看：

```text
08_review/
chapters/
README_OUTPUTS.md
logs/quality_report.md
logs/ocr_retry_report.md
logs/cleanup_warnings.md
logs/ocr_corrections_applied.csv
logs/ocr_corrections_review.csv
```

## 不会提交到 GitHub 的文件

下面这些已经写进 `.gitignore`：

```text
config.yaml
.env
.venv/
.cache/
output/
outputs/
workspace/
02_ocr_raw/
03_ordered_jp/
04_cleaned_jp/
04_corrected_jp/
05_glossary/
06_translated_zh/
08_review/
chapters/
logs/
*.whl
official_models/
```

所以你的真实配置、API Key、OCR 输出、Word 文件、EPUB 工作目录不会被提交。

仓库里只保留示例配置：

```text
assets/config.example.yaml
```

## 当前能力边界

已经可用：

- 扫描整本图片文件夹
- PaddleOCR 批量识别
- 低置信度/疑似缺字正文页自动增强重识别，并阻断未恢复页面进入翻译
- 竖排从右到左排序
- 生成 OCR 质量报告
- 章节边界检测
- 术语候选抽取
- 从 MediaWiki wiki 预填术语候选
- Word 审阅文件导出
- 中文输出说明生成

仍需继续完善：

- ruby / 振假名已做几何剥离与文本兜底，但仍建议在 `ruby_candidates.csv` 和 `ruby_inline_review.csv` 中抽查
- 复杂人物介绍页、彩页说明页分类
- 更自然的段落合并
- EPUB 自动制作

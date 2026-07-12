# 输出目录说明

这是一个“先审阅、后翻译、最后制作 EPUB”的工作目录。推荐处理顺序是：

```text
扫描目录 -> OCR -> 低质量页自动重识别 -> 竖排排序日文 -> 清洗日文 -> Word 审阅
-> 翻译 -> Word 审阅译文 -> 最后制作 EPUB
```

## 优先打开哪些文件
- `RELEASE_CONTENTS.html`
  当前 release 的全部结果名称、数量、体积、状态与概要。

- `08_review/index.html`
  推荐的人工复核首页。集中查看 OCR 阻断、长度提醒、翻译审计、章节完整性以及 Word 文件入口。

- `08_review/ocr_retry_report.html`
  OCR 重识别与视觉复核的逐页明细。

- `08_review/translation_chunk_audit.html`
  翻译分块的漏译、日文残留、异常长度和模型套话检查。

- `chapters/ch001_ocr.docx`  
  第一章 OCR 日文稿，用于人工校对 OCR。

- `chapters/ch001_zh.docx`  
  第一章中文译文稿，用于人工校对翻译。如果还没有配置 DeepSeek API，可能只是样稿或摘录。

- `chapters/ch001_bilingual.docx`  
  日文 OCR 与中文译文合并的双语 Word，适合对照审阅。

- `chapters/ch001_sentence_bilingual.docx`
  中日逐句对译 Word：日文句组下方紧跟现有中文译文。

- `chapters/创约13_中日逐句对译.docx`
  六章合并后的中日逐句对译稿。

## 各目录用途

- `00_manifest/manifest.json`  
  图片页序、页面类型、OCR 状态、置信度和生成文件路径。

- `00_manifest/chapter_boundaries.json`  
  自动检测出的章节起点和页码范围。

- `02_ocr_raw/`  
  PaddleOCR 的紧凑 JSON 输出。保留文字、置信度和坐标，用于排查 OCR、ruby 和版面问题。

- `03_ordered_jp/`  
  每页按竖排从右到左恢复后的日文文本。适合检查某一页的阅读顺序。

- `04_cleaned_jp/`  
  保守清洗后的日文文本。章节合并稿也放在这里。

- `05_glossary/glossary_candidates.csv`  
  自动抽取的人名/术语候选。需要人工确认后才能用于强制统一译名。

- `06_translated_zh/`  
  中文译文输出。

- `06_translated_zh/chunks/`
  分块翻译缓存。每块保留日文输入、中文输出和 JSON 元数据，用于断点续跑、问题定位和局部重译。

- `07_bilingual/sentence_alignment/`
  DeepSeek Pro 生成的日中单元编号映射、逐句对齐缓存和完整性摘要。正文不由模型重新翻译。

- `08_review/translation_chunk_audit.md` 与 `translation_chunk_audit.csv`
  自动检查漏译、日文残留、异常长度、OCR 疑问和模型说明文字。`review` 或 `fail` 必须先修复；`warn` 通常只是页码注释追溯提醒。

- `08_review/agent_self_review.md`
  Agent 对整本 OCR 阻断页、章节完整性和翻译分块状态的最终自检结论。

- `08_review/`
  OCR、振假名、章节、术语、翻译和 Word 文件的统一复核入口。
- `chapters/`  
  给人审阅的 Word 文件。通常优先看这个目录。

- `logs/quality_report.md`  
  OCR 低置信度页和需要人工检查的页面。

- `logs/ocr_retry_report.md`
  低置信度或正文疑似缺失页面的自动重识别结果。仍标为 `blocking_review` 的页面必须先处理，不能直接翻译。

- `logs/cleanup_warnings.md`  
  清洗阶段发现的疑似 ruby 混入、异常 OCR 行等问题。

## 当前阶段提醒

- Word 文件是审阅用交付件。
- 重识别后仍阻断翻译的 OCR 页面应先重新处理或人工修正文稿。
- EPUB 应该等 OCR 和翻译都审阅完成后再制作。
- 自动抽取的术语表只是候选，不应直接当作最终译名表。

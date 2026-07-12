---
name: jp-ln-ocr-epub
description: Process a folder of Japanese vertical light-novel page images into OCR text, Chinese translation, chapter DOCX files, and an EPUB using a release-template EPUB. Use when the user provides a whole book image folder, asks for Japanese vertical novel OCR, ruby/furigana handling, DeepSeek translation, chapter-based Word files, or EPUB production.
---

# JP LN OCR EPUB

Use this skill for review-first full-book Japanese light-novel image workflows:

```text
image folder -> manifest -> PaddleOCR -> vertical text reconstruction
-> OCR review package -> reviewed Japanese manuscript
-> DeepSeek translation -> translation review package
-> EPUB built from a template EPUB
```

## Inputs

Ask for or infer these paths:

- `input_dir`: folder containing the full book image set.
- `output_dir`: folder for generated manifest, OCR, DOCX, translation, and EPUB files.
- `template_epub`: optional EPUB whose CSS, fonts, and structure should be reused.
- `config`: optional YAML config. If absent, create one from `assets/config.example.yaml`.

Images may include cover, color pages, illustrations, title pages, table of contents, copyright pages, blank pages, and vertical body text.

## Required Tools

Prefer local deterministic tools for OCR and packaging:

- OCR: PaddleOCR / PaddlePaddle, with Japanese recognition.
- DOCX: `python-docx`.
- EPUB: Python `zipfile`, `beautifulsoup4`/`lxml`, or an EPUB library if already installed.
- Translation: DeepSeek API using `DEEPSEEK_API_KEY`.

Do not use DeepSeek for OCR unless the user explicitly has a vision/OCR-capable DeepSeek endpoint. Use DeepSeek for translation after OCR.

## Windows Setup

Prefer the bundled setup script instead of manual `pip` commands:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1 -Mode gpu-cu130
```

Use CPU mode when GPU/CUDA is unavailable:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1 -Mode cpu
```

The script creates `.venv`, installs Paddle/PaddleOCR and DOCX dependencies, uses a China mainland PyPI mirror by default, and runs an environment check.

The Windows setup is skill-local by default:

```text
.venv/             shared Python environment for Codex/OpenClaw
.cache/wheels/     Paddle wheel cache
.cache/paddle*/    Paddle/PaddleOCR cache
.cache/paddlex/    PaddleX model cache
.cache/pip/        pip cache
```

When Codex and OpenClaw run on the same machine, both should call `.venv\Scripts\python.exe` from this skill directory instead of creating separate environments.

## Review Gates

Do not rush from OCR to translation or from translation to EPUB. Use explicit review gates:

1. **OCR review gate**
   - Produce raw OCR JSON, ordered Japanese text, `quality_report.md`, and `ocr_retry_report.md`.
   - Automatically retry low-confidence or suspiciously short body pages before review.
   - Treat pages with `ocr_blocking_review=true` as translation blockers until repaired or explicitly confirmed by the user.
   - Stop for user review unless the user explicitly asks to continue.
   - Let the user correct OCR, page types, chapter splits, ruby handling, and glossary entries.

2. **Translation review gate**
   - Translate only reviewed Japanese chapter text.
   - Produce chapter Markdown/DOCX and translation notes.
   - Stop for user review before EPUB production.

3. **EPUB gate**
   - Build EPUB only after reviewed translation is available.
   - Treat EPUB as a packaging step, not as the place to fix OCR or translation errors.

## Workflow

1. **Scan the book folder**
   - Natural-sort image filenames.
   - Create `00_manifest/manifest.json`.
   - Classify pages as `cover`, `illustration`, `body`, `toc`, `copyright`, `blank`, or `unknown`.
   - Do not discard skipped pages; record them in the manifest.
   - Command:
     ```bash
     python scripts/book_pipeline.py scan --config config.yaml
     ```

2. **OCR body pages**
   - Use PaddleOCR as the default engine.
   - Keep raw OCR JSON per page in `output/02_ocr_raw/`.
   - Detect vertical text regions and order them by Japanese reading order:
     top-to-bottom inside each column, columns right-to-left.
   - Store ordered text per page in `output/03_ordered_jp/`.
   - Generate `logs/quality_report.md`.
   - Command:
     ```bash
     python scripts/ocr_paddle_book.py --config config.yaml
     ```

3. **Retry pages with missing body text**
   - A low-confidence page with visibly little text is not merely a warning; rerun OCR before any cleanup or translation.
   - Retry pages below the confidence threshold and body pages whose character count is abnormally small relative to nearby body pages.
   - Keep enhanced images under `01_preprocessed/ocr_retry/` and variant raw output under `02_ocr_raw/retry/`.
   - Save the chosen result back into `02_ocr_raw/page_*.json` and `03_ordered_jp/page_*.txt`.
   - Generate `logs/ocr_retry_report.md` and `logs/ocr_retry_report.csv`.
   - Command:
     ```bash
     python scripts/retry_low_confidence_ocr.py --config config.yaml --output-dir <output_dir>
     ```
   - Never translate pages still marked `ocr_blocking_review=true`.
   - Initial low-confidence pages remain blocked even if an enhanced retry looks better. The user reviews them in `ocr_retry_report.csv`, enters `accept` in `decision` for usable pages, then runs:
     ```bash
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step apply-ocr-review -OutputDir <output_dir>
     ```
   - The wrapper refreshes `08_review/` and `AGENT_CHECKLIST.md` after applying decisions.

4. **Handle ruby/furigana**
   - Ordinary pronunciation ruby may be removed from body text.
   - Ruby that changes meaning, names a character, or gives an alternate reading must be preserved in `glossary.yaml`.
   - Examples:
     - `上条当麻 / かみじょうとうま` -> glossary entry.
     - `魔神 / ネフテュス` -> preserve because ruby changes identity/meaning.
   - Never silently merge ruby into the main text as `上かみ条じょう...`.
   - If automatic ruby separation is uncertain, preserve the original line in `uncertain_items.md` and keep the body text conservative.

5. **Detect section markers and scene breaks**
   - Do not delete every isolated number as a page number.
   - Treat an isolated number near page corners as a likely page number.
   - Treat an isolated number inside the text flow, surrounded by whitespace or followed by new prose, as a section marker.
   - Preserve section markers as Markdown headings during review:
     ```markdown
     ## 2
     ```

6. **Build glossary candidates**
   - Extract likely person names, katakana names, terms joined by `=`, `＝`, `・`, and special ruby pairs.
   - Write candidates to `05_glossary/glossary_candidates.csv`.
   - If a relevant wiki is configured, use `scripts/import_wiki_glossary.py` to prefill `05_glossary/wiki_glossary_candidates.csv`.
   - If the wiki API blocks automated access, import a manually exported CSV with `--manual-csv`.
   - Treat wiki results as review candidates, not final truth; the user confirms `zh` and `status`.
   - Do not force final Chinese renderings automatically; mark them `pending_review`.

7. **Rebuild paragraphs**
   - Remove page numbers, page headers, footers, and isolated center digits.
   - Preserve dialogue blocks and nested quote distinctions.
   - Merge across page breaks when the previous page ends mid-sentence or with an unclosed quote.
   - Keep chapter boundaries. If uncertain, use image filename ranges until the user confirms titles.

8. **Stop for OCR review**
   - Ask the user to inspect `03_ordered_jp`, page types in manifest, `quality_report.md`, and `ocr_retry_report.md`.
   - If any page is marked `ocr_blocking_review=true`, resolve it before translation.
   - Do not translate unreviewed OCR unless the user explicitly chooses a fast draft mode.

9. **Generate chapter DOCX files**
   - Create one DOCX per chapter for OCR source text.
   - Preserve original paragraph structure.
   - Use stable styles:
     - `Chapter Title`
     - `JP Original`
     - `CN Translation`
     - `OCR Warning`
     - `Illustration Ref`

10. **Translate with DeepSeek**
   - Use the resumable chunk translator:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step translate -OutputDir <output_dir>
     ```
   - The translator injects only glossary entries found in the current chunk.
   - Cache reuse requires a matching source/model/prompt/glossary fingerprint; legacy cache is reused only after deterministic audit.
   - Never bypass the automatic chunk audit after translation.

11. **Review translation before layout**
   - Read `08_review/translation_chunk_audit.md` and `08_review/agent_self_review.md`.
   - `warn` is trace-only; `review` and `fail` block Word/EPUB layout.
   - Repair flagged chunks with:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step review-translation -OutputDir <output_dir>
     ```
   - The repair stage must sanitize model commentary, reassemble chapters, rerun the audit, and rerun the book self-review.
   - Do not build EPUB while any translation chunk is `review` or `fail`.

12. **Build sentence-aligned bilingual DOCX**
   - Use DeepSeek Pro only for monotonic ID alignment between the existing Japanese and Chinese units; do not ask Codex to retranslate or reproduce the full book.
   - Run:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step sentence-bilingual -OutputDir <output_dir>
     ```
   - Require every Japanese and Chinese unit to appear exactly once and in order before exporting.
   - Export one `chNNN_sentence_bilingual.docx` per chapter plus one combined book DOCX.
   - Preserve semantic ruby as real Word ruby OOXML when present.

13. **Build EPUB**
   - If a template EPUB is provided, unpack it and preserve CSS, fonts, metadata structure, and cover conventions.
   - Replace or generate XHTML chapter files.
   - Generate/refresh TOC and spine.
   - Repack using EPUB zip rules: `mimetype` must be first and uncompressed.

14. **Validate**
   - Confirm all body pages have OCR output or explicit skip reasons.
   - Confirm chapter files exist.
   - Confirm glossary is updated.
   - Confirm EPUB opens structurally: mimetype, container, OPF, spine, nav/NCX as applicable.

15. **Clean temporary files**
   - After a completed run, remove disposable temp folders and Python script caches.
   - Keep review artifacts, OCR JSON, ordered Japanese text, cleaned Japanese text, glossary CSV, DOCX, and logs.
   - Do not delete `.cache/wheels`, downloaded OCR models, or `.venv` by default; they are reusable runtime assets.
   - Command:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step cleanup -OutputDir <output_dir>
     ```
   - Only use `-IncludeVenvPycache` for a deep cleanup when startup speed is less important than disk cleanup.

16. **Agent self-check**
   - Before ending a run, generate an agent checklist:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1 -Step agent-checklist -OutputDir <output_dir>
     ```
   - Do not claim review artifacts exist unless `AGENT_CHECKLIST.md` marks the review files as OK.
   - If review files are missing, run `review-pack` and then regenerate `agent-checklist`.

## Output Layout

Use this layout unless the user asks otherwise:

```text
output/
  00_manifest/
    manifest.json
  01_preprocessed/
    ocr_retry/
  02_ocr_raw/
    page_0001.json
    retry/
  03_ordered_jp/
    page_0001.txt
  04_cleaned_jp/
    chapter_01.txt
  05_glossary/
    glossary.yaml
  06_translated_zh/
    chapter_01.zh.md
  07_bilingual/
    chapter_01.bilingual.md
  08_review/
    README_REVIEW.md
    low_confidence_pages.md
    ocr_retry_report.md
    ocr_retry_report.csv
    cleanup_warnings.md
    glossary_candidates.csv
    chapter_boundaries_review.md
    docx_review_index.md
  AGENT_CHECKLIST.md
  AGENT_CHECKLIST.json
  logs/
    quality_report.md
    errors.json
  glossary.yaml
  uncertain_items.md
  chapters/
    ch001_ocr.docx
    ch001_bilingual.docx
    ch001_zh.docx
  markdown/
    ch001_bilingual.md
    ch001_zh.md
  epub_work/
  final.epub
```

## User-Facing Language

Use Simplified Chinese for user-facing review artifacts by default:

- `README_OUTPUTS.md`
- `08_review/index.html` and the dedicated OCR/translation/self-review HTML reports
- Prefer HTML as the human review entry point; retain Markdown/CSV/JSON for traceability and agent use.
- `quality_report.md`
- `cleanup_warnings.md`
- DOCX headings and review notes
- translation notes and glossary review instructions

Keep technical directory names and machine-readable keys in English for tool compatibility:

- `00_manifest`
- `02_ocr_raw`
- `03_ordered_jp`
- `chapter_boundaries.json`
- JSON/YAML/CSV field names

If the user requests another language, follow that request for user-facing files only.

## Batch/Resume Rules

Full books are long-running. Always support resume behavior:

- Reuse existing `02_ocr_raw` and `03_ordered_jp` unless the user asks to rerun OCR.
- Reuse existing translations unless the source chunk or glossary changed.
- Save state after each page and each chapter.
- If a step fails, report the exact page/chapter and continue only when safe.

## Current Executable Stages

This skill currently provides executable scripts for:

- `scripts/book_pipeline.py scan`: image discovery, natural sorting, numbered output directory setup, and manifest creation.
- `scripts/ocr_paddle_book.py`: PaddleOCR batch OCR, raw JSON output, simple vertical right-to-left ordering, OCR-derived page classification, and quality report generation.
- `scripts/retry_low_confidence_ocr.py`: retry low-confidence or suspiciously short pages with enhanced variants, select the most complete result, and block unresolved pages from translation.
- `scripts/apply_ocr_retry_review.py`: apply human acceptance decisions from the OCR retry CSV and release verified pages for translation.
- `scripts/apply_page_overrides.py`: apply visually reviewed page text/type decisions and synchronize retry reports.
- `scripts/sync_ocr_review_state.py`: reconcile stale OCR retry CSV status with explicit manifest review decisions.
- `scripts/clean_ocr_japanese.py`: first-pass Japanese cleanup, section marker preservation, ruby-contamination warnings, and glossary candidate extraction.
- `scripts/import_wiki_glossary.py`: import glossary candidates from a MediaWiki-compatible wiki such as Toaru HuijiWiki.
- `scripts/deepseek_translate.py`: single reviewed text file translation with DeepSeek.
- `scripts/translate_chapters_deepseek.py`: resumable chapter chunk translation with relevant-term filtering, cache fingerprints, and pre-save hard-error validation.
- `scripts/audit_translation_chunks.py`: deterministic leakage, loss, length, page-marker, OCR-note, and model-commentary audit.
- `scripts/review_translation_chunks.py`: DeepSeek quality-model repair for hard failures and OCR-question chunks.
- `scripts/repair_translation_chunk_split.py`: smaller-segment fallback for a chunk that still fails whole-chunk repair.
- `scripts/sanitize_translation_chunks.py`: remove reviewer chat wrappers, restore better backups, and reassemble chapter Markdown.
- `scripts/self_review_book.py`: combine OCR blockers, chapter presence, and chunk-audit counts into the final agent report.
- `scripts/export_docx_chapter.py`: export reviewed Japanese Markdown and optional Chinese Markdown to `*_ocr.docx`, `*_zh.docx`, and `*_bilingual.docx`.
- `scripts/align_bilingual_chunks.py`: use DeepSeek Pro to produce resumable monotonic Japanese/Chinese unit-ID mappings without retranslating text.
- `scripts/repair_bilingual_alignment.py`: recursively split and repair one difficult alignment chunk when the normal alignment pass cannot produce complete monotonic IDs.
- `scripts/export_sentence_bilingual_docx.py`: export sentence-aligned chapter and combined DOCX files, including Word ruby OOXML.
- `scripts/build_review_pack.py`: collect human-review materials into `08_review/`.
- `scripts/write_review_html.py`: generate the Chinese static HTML review dashboard and dedicated report pages.
- `scripts/write_release_inventory.py`: generate the root HTML/JSON inventory of all current release artifacts.

Treat DOCX chapter export, chapter merge, and EPUB packaging as later stages unless the user asks to implement them.

## DeepSeek Prompt Contract

Use a structured prompt:

```text
You are translating a Japanese vertical light novel into Simplified Chinese.
Preserve chapter structure, paragraph breaks, dialogue rhythm, names, honorific nuance, and glossary consistency.
If the Japanese source appears corrupted by OCR, mark it as [OCR疑问: ...] and infer only when context is strong.
Return:
1. Chinese translation
2. New or changed glossary entries
3. OCR uncertainty notes
```

## OpenClaw Usage

If running in OpenClaw or another AgentSkills-compatible agent:

1. Copy this folder to the agent skills directory, for example:
   `~/.openclaw/skills/jp-ln-ocr-epub/`
2. Make the skill visible to the target agent in that agent's skills config.
3. Give a task with explicit paths:

```text
Use jp-ln-ocr-epub.
input_dir: G:/books/example/images
output_dir: G:/books/example/output
template_epub: G:/books/templates/release_template.epub

Run the full pipeline:
scan images, OCR body pages with PaddleOCR, generate chapter OCR DOCX files,
translate with DeepSeek, generate bilingual chapter DOCX files, build EPUB from template,
and produce glossary.yaml plus uncertain_items.md.
```

## Reference Files

Load these only when needed:

- `references/ocr_rules.md`: vertical OCR, ruby, page classification, and paragraph repair rules.
- `references/translation_style.md`: Chinese light-novel translation style and DeepSeek prompt details.
- `references/epub_rules.md`: template EPUB reuse and packaging checks.

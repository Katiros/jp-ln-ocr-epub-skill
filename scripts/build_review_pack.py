#!/usr/bin/env python3
"""Build a Chinese human-review pack under 08_review/."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any

from sync_ocr_review_state import sync_output
from write_release_inventory import generate as generate_release_inventory
from write_review_html import generate as generate_review_html


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8-sig"))


def copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def write_low_confidence(output_dir: Path, review_dir: Path, threshold: float) -> None:
    manifest = read_json(output_dir / "00_manifest" / "manifest.json")
    lines = ["# 低置信度与异常页面", ""]
    if not manifest:
        lines.append("- 未找到 `00_manifest/manifest.json`。")
        (review_dir / "low_confidence_pages.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return

    pages = manifest.get("pages", [])
    low_pages = []
    error_pages = []
    review_pages = []
    blocking_pages = []
    for page in pages:
        conf = page.get("mean_confidence")
        status = page.get("ocr_status")
        kind = page.get("kind")
        if isinstance(conf, (int, float)) and conf < threshold:
            low_pages.append(page)
        if status == "error":
            error_pages.append(page)
        if kind in {"unknown", "chapter", "toc", "copyright"}:
            review_pages.append(page)
        if page.get("ocr_blocking_review"):
            blocking_pages.append(page)

    lines.append(f"- OCR 置信度阈值：`{threshold}`")
    lines.append(f"- 低置信度页面数：`{len(low_pages)}`")
    lines.append(f"- OCR 错误页面数：`{len(error_pages)}`")
    lines.append(f"- 建议复核页面数：`{len(review_pages)}`")
    lines.append(f"- 重识别后仍阻断翻译的页面数：`{len(blocking_pages)}`")
    lines.append("")

    def add_pages(title: str, items: list[dict[str, Any]]) -> None:
        lines.append(f"## {title}")
        if not items:
            lines.append("- 无")
            lines.append("")
            return
        for page in items:
            index = int(page.get("index", 0))
            ordered = page.get("ordered_jp", "")
            target = f"../03_ordered_jp/page_{index:04d}.txt"
            lines.append(
                f"- page `{index:04d}` | type=`{page.get('kind')}` | "
                f"status=`{page.get('ocr_status')}` | conf=`{page.get('mean_confidence')}` | "
                f"[查看 OCR 文本]({target}) | `{page.get('file')}`"
            )
            if ordered and not Path(str(ordered)).exists():
                lines.append(f"  - manifest 记录的文本路径不存在：`{ordered}`")
        lines.append("")

    add_pages("低置信度页面", low_pages)
    add_pages("OCR 错误页面", error_pages)
    add_pages("重识别后仍需人工处理，禁止直接翻译", blocking_pages)
    add_pages("页面类型建议复核", review_pages)
    (review_dir / "low_confidence_pages.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_chapter_summary(output_dir: Path, review_dir: Path) -> None:
    data = read_json(output_dir / "00_manifest" / "chapter_boundaries.json")
    lines = ["# 章节边界复核", ""]
    if not data:
        lines.append("- 未找到 `00_manifest/chapter_boundaries.json`。请先运行章节检测。")
    else:
        ranges = data.get("ranges", [])
        if not ranges:
            lines.append("- 没有检测到章节边界。")
        for item in ranges:
            lines.append(
                f"- `{item.get('marker')}`：page `{item.get('start_page')}`"
                f" 到 `{item.get('end_page_inclusive')}`；标题片段：`{item.get('title_snippet')}`"
            )
    (review_dir / "chapter_boundaries_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_glossary_review(output_dir: Path, review_dir: Path) -> None:
    src = output_dir / "05_glossary" / "glossary_candidates.csv"
    dst = review_dir / "glossary_candidates.csv"
    copied = copy_if_exists(src, dst)
    wiki_src = output_dir / "05_glossary" / "wiki_glossary_candidates.csv"
    wiki_dst = review_dir / "wiki_glossary_candidates.csv"
    wiki_copied = copy_if_exists(wiki_src, wiki_dst)
    draft_src = output_dir / "05_glossary" / "glossary_draft.csv"
    draft_dst = review_dir / "glossary_draft.csv"
    draft_copied = copy_if_exists(draft_src, draft_dst)
    translation_src = output_dir / "05_glossary" / "glossary_for_translation.txt"
    translation_dst = review_dir / "glossary_for_translation.txt"
    translation_copied = copy_if_exists(translation_src, translation_dst)
    rejected_src = output_dir / "05_glossary" / "glossary_for_translation_rejected.csv"
    rejected_dst = review_dir / "glossary_for_translation_rejected.csv"
    rejected_copied = copy_if_exists(rejected_src, rejected_dst)
    ocr_ruby_src = output_dir / "logs" / "ruby_candidates.csv"
    ocr_ruby_dst = review_dir / "ruby_candidates.csv"
    ocr_ruby_copied = copy_if_exists(ocr_ruby_src, ocr_ruby_dst)
    grouped_ruby_src = output_dir / "logs" / "ruby_candidates_grouped.csv"
    grouped_ruby_dst = review_dir / "ruby_candidates_grouped.csv"
    grouped_ruby_copied = copy_if_exists(grouped_ruby_src, grouped_ruby_dst)
    inline_ruby_src = output_dir / "logs" / "ruby_inline_review.csv"
    inline_ruby_dst = review_dir / "ruby_inline_review.csv"
    inline_ruby_copied = copy_if_exists(inline_ruby_src, inline_ruby_dst)
    corrections_applied_src = output_dir / "logs" / "ocr_corrections_applied.csv"
    corrections_applied_dst = review_dir / "ocr_corrections_applied.csv"
    corrections_applied_copied = copy_if_exists(corrections_applied_src, corrections_applied_dst)
    corrections_review_src = output_dir / "logs" / "ocr_corrections_review.csv"
    corrections_review_dst = review_dir / "ocr_corrections_review.csv"
    corrections_review_copied = copy_if_exists(corrections_review_src, corrections_review_dst)
    retry_report_src = output_dir / "logs" / "ocr_retry_report.md"
    retry_report_dst = review_dir / "ocr_retry_report.md"
    retry_report_copied = copy_if_exists(retry_report_src, retry_report_dst)
    retry_csv_src = output_dir / "logs" / "ocr_retry_report.csv"
    retry_csv_dst = review_dir / "ocr_retry_report.csv"
    retry_csv_copied = copy_if_exists(retry_csv_src, retry_csv_dst)
    lines = ["# 术语表复核", ""]
    if not copied:
        lines.append("- 未找到 `05_glossary/glossary_candidates.csv`。")
    else:
        count = 0
        with dst.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for _ in reader:
                count += 1
        lines.append(f"- 已复制术语候选：`{count}` 条。")
        lines.append("- 请确认人名、组织名、魔法/术式名和固定译名。")
        lines.append("- 确认后可把 `status` 改为 `confirmed`，并填写 `zh`。")
    if wiki_copied:
        lines.append("- 已复制 wiki 预填充术语候选：`wiki_glossary_candidates.csv`。")
        lines.append("- wiki 候选仍需人工确认，不会直接覆盖最终术语表。")
    if draft_copied:
        lines.append("- 已生成初版术语表：`glossary_draft.csv`。")
        lines.append("- 请优先复核这一份：修改 `zh`，把确认项的 `status` 改为 `confirmed`。")
    if translation_copied:
        lines.append("- 已生成翻译用术语表：`glossary_for_translation.txt`。")
        lines.append("- DeepSeek 翻译时请优先使用这份过滤后的术语表。")
    if rejected_copied:
        lines.append("- 已生成过滤明细：`glossary_for_translation_rejected.csv`，可查看哪些碎片没有进入翻译。")
    if ocr_ruby_copied:
        lines.append("- 已复制 OCR 阶段剥离的振假名候选：`ruby_candidates.csv`。")
    if grouped_ruby_copied:
        lines.append("- 已复制合并后的振假名审阅表：`ruby_candidates_grouped.csv`。优先看这份。")
    if inline_ruby_copied:
        lines.append("- 已复制 clean 阶段文本内剥离的振假名记录：`ruby_inline_review.csv`。")
    if corrections_applied_copied:
        lines.append("- 已复制自动 OCR 校正记录：`ocr_corrections_applied.csv`。")
    if corrections_review_copied:
        lines.append("- 已复制 OCR 校正待复核提醒：`ocr_corrections_review.csv`。")
    if retry_report_copied and retry_csv_copied:
        lines.append("- 已复制 OCR 自动重识别报告：`ocr_retry_report.md` 与 `ocr_retry_report.csv`。仍标为 `blocking_review` 的页面禁止直接翻译。")
    (review_dir / "glossary_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_docx_index(output_dir: Path, review_dir: Path) -> None:
    lines = ["# Word 审阅文件索引", ""]
    chapters = output_dir / "chapters"
    files = sorted(chapters.glob("*.docx")) if chapters.exists() else []
    if not files:
        lines.append("- 未找到 Word 审阅文件。请先运行 `export_docx_chapter.py`。")
    else:
        for file in files:
            lines.append(f"- [{file.name}](../chapters/{file.name})")
    (review_dir / "docx_review_index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_readme(output_dir: Path, review_dir: Path) -> None:
    files = [
        ("low_confidence_pages.md", "低置信度、OCR 错误和建议复核页面。"),
        ("cleanup_warnings.md", "疑似 ruby 混入、异常 OCR 行等清洗警告。"),
        ("ruby_candidates.csv", "OCR 几何阶段剥离出正文的振假名候选。"),
        ("ruby_candidates_grouped.csv", "按相邻位置合并后的振假名候选，优先审阅这份。"),
        ("ruby_inline_review.csv", "clean 阶段从同一行文本中剥离的内嵌振假名记录。"),
        ("ocr_corrections_applied.csv", "自动应用的 OCR 日文校正，如促音、长音、固定名。"),
        ("ocr_corrections_review.csv", "未自动修改、但建议人工留意的促音/长音/标点候选。"),
        ("ocr_retry_report.md", "低置信度或疑似缺字页面的自动重识别结果，含翻译阻断状态。"),
        ("ocr_retry_report.csv", "每页重识别前后字数、置信度和所选增强方案明细。"),
        ("glossary_candidates.csv", "自动抽取的人名/术语候选，需要人工确认。"),
        ("wiki_glossary_candidates.csv", "从 wiki 预填充的人名/术语候选，需要人工确认。"),
        ("glossary_draft.csv", "已自动填入译名草案的初版术语表，优先复核这份。"),
        ("glossary_for_translation.txt", "过滤后的翻译用术语表，给 DeepSeek prompt 使用。"),
        ("glossary_for_translation_rejected.csv", "未进入翻译术语表的条目与原因。"),
        ("glossary_review.md", "术语表复核说明。"),
        ("chapter_boundaries_review.md", "章节边界检测结果的中文摘要。"),
        ("docx_review_index.md", "Word 审阅文件索引。"),
        ("quality_report.md", "OCR 质量报告原始副本。"),
        ("index.html", "推荐的人工复核首页，集中展示 OCR、翻译、章节和 Word 状态。"),
        ("ocr_retry_report.html", "OCR 重识别与视觉复核 HTML 明细。"),
        ("translation_chunk_audit.html", "翻译 chunk 自动审计 HTML 明细。"),
        ("agent_self_review.html", "整本书 Agent 自检 HTML 版。"),
        ("translation_chunk_audit.md", "翻译分块自动审计摘要；review/fail 会阻断排版。"),
        ("translation_chunk_audit.csv", "逐 chunk 审计指标，便于 Agent 精确定位重译。"),
        ("agent_self_review.md", "整本 OCR、章节和翻译完整性的最终 Agent 自检。"),
    ]
    lines = [
        "# 人工复核中心",
        "",
        "这个目录汇总了需要人工看的材料。正常审阅时，优先打开这里，而不是在各阶段目录里到处找。",
        "",
        "## 建议审阅顺序",
        "",
        "1. 优先打开 `index.html`，先看自动门槛和整本书总览。",
        "2. 打开 `ocr_retry_report.html`，确认没有仍标为 `blocking_review` 的正文页。",
        "3. 打开 `translation_chunk_audit.html`，确认 `review=0` 且 `fail=0`。",
        "4. 打开 `agent_self_review.html`，确认没有 OCR 阻断页和缺失章节。",
        "5. 需要追溯时，再看 `low_confidence_pages.md`、`cleanup_warnings.md` 和 CSV 原始数据。",
        "6. 打开 `chapter_boundaries_review.md`，确认章节边界是否正确。",
        "7. 如果存在 `glossary_draft.csv`，复核初版术语表。",
        "8. 打开 `docx_review_index.md`，进入 Word 文件校对 OCR 或译文。",
        "",
        "## 文件说明",
        "",
    ]
    for name, desc in files:
        exists = "存在" if (review_dir / name).exists() else "未生成"
        lines.append(f"- `{name}`：{desc}（{exists}）")
    lines.extend(
        [
            "",
            "## 注意",
            "",
            "- `08_review/` 是汇总入口，不是唯一数据源。",
            "- 原始 OCR JSON 仍在 `02_ocr_raw/`。",
            "- 每页排序后的日文仍在 `03_ordered_jp/`。",
            "- 清洗后的日文和章节稿仍在 `04_cleaned_jp/`。",
            "- Word 文件仍在 `chapters/`。",
        ]
    )
    (review_dir / "README_REVIEW.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 08_review human-review pack")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--confidence-threshold", type=float, default=0.82)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    review_dir = output_dir / "08_review"
    review_dir.mkdir(parents=True, exist_ok=True)
    sync_output(output_dir)

    copy_if_exists(output_dir / "logs" / "quality_report.md", review_dir / "quality_report.md")
    copy_if_exists(output_dir / "logs" / "cleanup_warnings.md", review_dir / "cleanup_warnings.md")
    copy_if_exists(output_dir / "logs" / "ruby_candidates.csv", review_dir / "ruby_candidates.csv")
    copy_if_exists(output_dir / "logs" / "ruby_candidates_grouped.csv", review_dir / "ruby_candidates_grouped.csv")
    copy_if_exists(output_dir / "logs" / "ruby_inline_review.csv", review_dir / "ruby_inline_review.csv")
    copy_if_exists(output_dir / "logs" / "ocr_corrections_applied.csv", review_dir / "ocr_corrections_applied.csv")
    copy_if_exists(output_dir / "logs" / "ocr_corrections_review.csv", review_dir / "ocr_corrections_review.csv")
    copy_if_exists(output_dir / "logs" / "ocr_retry_report.md", review_dir / "ocr_retry_report.md")
    copy_if_exists(output_dir / "logs" / "ocr_retry_report.csv", review_dir / "ocr_retry_report.csv")
    copy_if_exists(output_dir / "00_manifest" / "chapter_boundaries.json", review_dir / "chapter_boundaries.json")
    write_low_confidence(output_dir, review_dir, args.confidence_threshold)
    write_chapter_summary(output_dir, review_dir)
    write_glossary_review(output_dir, review_dir)
    write_docx_index(output_dir, review_dir)
    generate_review_html(output_dir)
    write_readme(output_dir, review_dir)
    generate_release_inventory(output_dir)
    print(review_dir)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Write a self-check checklist for agents running this skill."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


CHECKS = [
    ("manifest", "00_manifest/manifest.json", "必须存在。记录输入页序、OCR 状态和断点信息。"),
    ("quality_report", "logs/quality_report.md", "OCR 后必须存在。用于人工检查低置信度页。"),
    ("ocr_retry_report", "logs/ocr_retry_report.md", "OCR 后应存在。低置信度或明显缺字页面必须先自动重识别，仍失败的页面阻断翻译。"),
    ("ordered_jp", "03_ordered_jp", "OCR 后应包含 page_*.txt。"),
    ("cleaned_jp", "04_cleaned_jp", "clean 后应包含 page_*.txt，章节合并后应包含 chapter_*.jp.md。"),
    ("corrected_jp", "04_corrected_jp", "correct-ocr 后应存在。翻译前优先使用这份校正稿。"),
    ("cleanup_warnings", "logs/cleanup_warnings.md", "clean 后必须存在。记录疑似 ruby/OCR 异常。"),
    ("ocr_ruby_candidates", "logs/ruby_candidates.csv", "OCR 后必须存在。记录已从正文流剥离的振假名候选。"),
    ("ocr_ruby_candidates_grouped", "logs/ruby_candidates_grouped.csv", "OCR 后应存在。合并相邻振假名，方便人工审阅。"),
    ("inline_ruby_review", "logs/ruby_inline_review.csv", "clean 后必须存在。记录文本内被剥离的振假名。"),
    ("ocr_corrections_applied", "logs/ocr_corrections_applied.csv", "correct-ocr 后应存在。自动应用的促音/长音/固定名校正。"),
    ("ocr_corrections_review", "logs/ocr_corrections_review.csv", "correct-ocr 后应存在。需要人工留意的标点/促音候选。"),
    ("glossary_candidates", "05_glossary/glossary_candidates.csv", "clean 后必须存在。原始术语候选。"),
    ("glossary_draft", "05_glossary/glossary_draft.csv", "draft-glossary 后应存在。人工复核初版。"),
    ("translation_glossary", "05_glossary/glossary_for_translation.txt", "build-translation-glossary 后应存在。DeepSeek 翻译优先使用它。"),
    ("chapter_boundaries", "00_manifest/chapter_boundaries.json", "detect-chapters 后应存在。"),
    ("review_readme", "08_review/README_REVIEW.md", "review-pack 后必须存在。人工复核入口。"),
    ("review_html", "08_review/index.html", "review-pack 后必须存在。人工复核优先打开的 HTML 首页。"),
    ("review_low_confidence", "08_review/low_confidence_pages.md", "review-pack 后必须存在。"),
    ("review_ocr_retry", "08_review/ocr_retry_report.md", "review-pack 后应存在。确认没有 `blocking_review` 页面后才可翻译。"),
    ("review_cleanup_warnings", "08_review/cleanup_warnings.md", "review-pack 后必须存在。"),
    ("review_ruby_candidates", "08_review/ruby_candidates.csv", "review-pack 后应存在。OCR 阶段振假名剥离复核。"),
    ("review_ruby_grouped", "08_review/ruby_candidates_grouped.csv", "review-pack 后应存在。优先审阅的合并振假名表。"),
    ("review_inline_ruby", "08_review/ruby_inline_review.csv", "review-pack 后应存在。文本内振假名剥离复核。"),
    ("review_ocr_corrections_applied", "08_review/ocr_corrections_applied.csv", "review-pack 后应存在。自动 OCR 校正复核。"),
    ("review_ocr_corrections_review", "08_review/ocr_corrections_review.csv", "review-pack 后应存在。OCR 校正待复核提醒。"),
    ("review_glossary", "08_review/glossary_review.md", "review-pack 后必须存在。"),
    ("review_chapters", "08_review/chapter_boundaries_review.md", "review-pack 后必须存在。"),
    ("review_docx_index", "08_review/docx_review_index.md", "review-pack 后必须存在。"),
    ("output_readme", "README_OUTPUTS.md", "write-readme 后必须存在。解释输出目录用途。"),
    ("release_contents", "RELEASE_CONTENTS.html", "review-pack 后必须存在。列出当前 release 的全部结果名称与概要。"),
    ("chapters_docx", "chapters", "export-docx 后应包含 ch*.docx。"),
]


def path_status(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    exists = path.exists()
    item: dict[str, Any] = {
        "path": relative,
        "exists": exists,
        "is_dir": path.is_dir() if exists else False,
        "file_count": 0,
        "size": 0,
    }
    if not exists:
        return item
    if path.is_dir():
        files = [child for child in path.rglob("*") if child.is_file()]
        item["file_count"] = len(files)
        item["size"] = sum(child.stat().st_size for child in files)
    else:
        item["file_count"] = 1
        item["size"] = path.stat().st_size
    return item


def status_label(item: dict[str, Any]) -> str:
    if not item["exists"]:
        return "MISSING"
    if item["file_count"] == 0 or item["size"] == 0:
        return "EMPTY"
    return "OK"


def build_checks(output_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for key, relative, description in CHECKS:
        item = path_status(output_dir, relative)
        item.update({"key": key, "description": description, "status": status_label(item)})
        rows.append(item)
    translation_dir = output_dir / "06_translated_zh"
    if any(translation_dir.glob("chapter_*.zh.md")):
        for key, relative, description in (
            (
                "translation_chunks",
                "06_translated_zh/chunks",
                "\u7ffb\u8bd1 chunk \u6e90\u6587\u3001\u8bd1\u6587\u548c\u7f13\u5b58\u5143\u6570\u636e\u3002",
            ),
            (
                "translation_audit",
                "08_review/translation_chunk_audit.csv",
                "\u5206\u5757\u6f0f\u8bd1\u3001\u65e5\u6587\u6b8b\u7559\u3001\u5f02\u5e38\u957f\u5ea6\u548c\u6a21\u578b\u5957\u8bdd\u5ba1\u8ba1\u3002",
            ),
            (
                "agent_self_review",
                "08_review/agent_self_review.md",
                "\u6574\u672c OCR \u4e0e\u7ffb\u8bd1\u7684\u6700\u7ec8\u81ea\u5ba1\u62a5\u544a\u3002",
            ),
        ):
            item = path_status(output_dir, relative)
            item.update({"key": key, "description": description, "status": status_label(item)})
            rows.append(item)

        audit_path = output_dir / "08_review" / "translation_chunk_audit.csv"
        if audit_path.exists():
            with audit_path.open("r", encoding="utf-8-sig", newline="") as handle:
                audit_rows = list(csv.DictReader(handle))
            blocked_translation = [
                item for item in audit_rows if item.get("status") in {"review", "fail"}
            ]
            if blocked_translation:
                rows.append(
                    {
                        "key": "translation_blocking_chunks",
                        "path": "08_review/translation_chunk_audit.csv",
                        "exists": True,
                        "is_dir": False,
                        "file_count": len(blocked_translation),
                        "size": audit_path.stat().st_size,
                        "status": "BLOCKED",
                        "description": (
                            f"\u4ecd\u6709 {len(blocked_translation)} \u4e2a\u7ffb\u8bd1 chunk "
                            "\u5b58\u5728\u786c\u9519\u8bef\u6216\u9700\u8981\u6a21\u578b\u590d\u6838\uff0c\u7981\u6b62\u8fdb\u5165 EPUB\u3002"
                        ),
                    }
                )

    alignment_summary = output_dir / "07_bilingual" / "sentence_alignment" / "alignment_summary.json"
    if alignment_summary.exists():
        alignment = json.loads(alignment_summary.read_text(encoding="utf-8"))
        aligned_chapters = sorted({item.get("chapter") for item in alignment.get("chunks", [])})
        sentence_docs = sorted((output_dir / "chapters").glob("ch*_sentence_bilingual.docx"))
        combined_docs = sorted((output_dir / "chapters").glob("*_中日逐句对译.docx"))
        complete = bool(alignment.get("complete")) and not alignment.get("failures")
        status = "OK" if complete and len(sentence_docs) == len(aligned_chapters) and combined_docs else "BLOCKED"
        rows.append(
            {
                "key": "sentence_bilingual",
                "path": "07_bilingual/sentence_alignment",
                "exists": True,
                "is_dir": True,
                "file_count": len(sentence_docs) + len(combined_docs),
                "size": sum(item.stat().st_size for item in sentence_docs + combined_docs),
                "status": status,
                "description": (
                    f"逐句对译：{len(aligned_chapters)} 章对齐，{len(sentence_docs)} 份章节 Word，"
                    f"合并稿 {len(combined_docs)} 份。编号映射或 Word 不完整时阻断交付。"
                ),
            }
        )
    review_cleanup = output_dir / "08_review" / "cleanup_warnings.md"
    for row in rows:
        if row["key"] == "cleanup_warnings" and row["status"] == "MISSING" and review_cleanup.exists():
            row["status"] = "WARN"
            row["description"] += " 根目录日志缺失，但 08_review/cleanup_warnings.md 存在。"
    manifest_path = output_dir / "00_manifest" / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        blocked = [
            page for page in manifest.get("pages", [])
            if page.get("ocr_blocking_review")
        ]
        if blocked:
            rows.append(
                {
                    "key": "ocr_blocking_pages",
                    "path": "00_manifest/manifest.json",
                    "exists": True,
                    "is_dir": False,
                    "file_count": len(blocked),
                    "size": manifest_path.stat().st_size,
                    "status": "BLOCKED",
                    "description": f"仍有 {len(blocked)} 页 OCR 重识别失败或内容明显不全，确认修复前不得进入翻译。",
                }
            )
    return rows


def write_markdown(output_dir: Path, rows: list[dict[str, Any]], path: Path) -> None:
    missing = [row for row in rows if row["status"] in {"MISSING", "EMPTY"}]
    warnings = [row for row in rows if row["status"] == "WARN"]
    blocked = [row for row in rows if row["status"] == "BLOCKED"]
    blocked_pages = sum(int(row.get("file_count", 0)) for row in blocked)
    lines = [
        "# Agent Self-Check Checklist",
        "",
        "这个文件给 Codex/OpenClaw 自查用。结束任务前必须确认 review 文件和关键阶段产物不是漏生成状态。",
        "",
        f"- Output dir: `{output_dir}`",
        f"- Missing/empty checks: `{len(missing)}`",
        f"- Warnings: `{len(warnings)}`",
        f"- Translation-blocking OCR pages: `{blocked_pages}`",
        "",
        "## 必须处理的问题",
        "",
    ]
    if not missing and not blocked:
        lines.append("- 无。")
    else:
        for row in missing:
            lines.append(f"- [{row['status']}] `{row['path']}`：{row['description']}")
        for row in blocked:
            lines.append(f"- [BLOCKED] `{row['path']}`：{row['description']}")
    if warnings:
        lines.extend(["", "## 警告", ""])
        for row in warnings:
            lines.append(f"- [WARN] `{row['path']}`：{row['description']}")

    lines.extend(["", "## 全量检查", "", "| 状态 | 路径 | 文件数 | 大小 | 说明 |", "|---|---|---:|---:|---|"])
    for row in rows:
        lines.append(
            f"| {row['status']} | `{row['path']}` | {row['file_count']} | {row['size']} | {row['description']} |"
        )

    lines.extend(
        [
            "",
            "## Agent 结束前要求",
            "",
            "- 如果 `08_review/README_REVIEW.md` 缺失，必须先运行 `review-pack`。",
            "- 如果 `README_OUTPUTS.md` 缺失，必须先运行 `write-readme`。",
            "- 如果 `glossary_for_translation.txt` 缺失，翻译前必须先运行 `build-translation-glossary`。",
            "- 如果有 `ocr_blocking_review=true` 页面，必须重新 OCR 或人工补正文，不能直接翻译。",
            "- 如果 `chapters/` 没有 Word 文件，不要声称已经生成 Word 审阅稿。",
            "- 如果 `06_translated_zh/` 为空，不要声称已经完成翻译。",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Write agent self-check checklist")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = build_checks(output_dir)
    write_markdown(output_dir, rows, output_dir / "AGENT_CHECKLIST.md")
    (output_dir / "AGENT_CHECKLIST.json").write_text(
        json.dumps({"output_dir": str(output_dir), "checks": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(output_dir / "AGENT_CHECKLIST.md")


if __name__ == "__main__":
    main()

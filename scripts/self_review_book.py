#!/usr/bin/env python3
"""Write a self-review report for OCR and translation artifacts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from audit_translation_chunks import audit_tree, write_reports


KANA_RE = re.compile(r"[ぁ-んァ-ヴー]")
OCR_NOTE_RE = re.compile(r"\[OCR疑问[^\]]*\]")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def file_stats(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return {
        "path": str(path),
        "exists": path.exists(),
        "chars": len(text),
        "kana_count": len(KANA_RE.findall(text)),
        "ocr_note_count": len(OCR_NOTE_RE.findall(text)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Self-review OCR and translation output")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    review_dir = output_dir / "08_review"
    review_dir.mkdir(parents=True, exist_ok=True)
    translation_rows = audit_tree(output_dir / "06_translated_zh" / "chunks")
    translation_counts = {
        status: sum(row.get("status") == status for row in translation_rows)
        for status in ("pass", "warn", "review", "fail")
    }
    if translation_rows:
        write_reports(
            translation_rows,
            review_dir / "translation_chunk_audit.csv",
            review_dir / "translation_chunk_audit.md",
        )
    manifest = read_json(output_dir / "00_manifest" / "manifest.json")
    pages = manifest.get("pages", [])
    blockers = [page for page in pages if page.get("ocr_blocking_review")]
    low_conf = [
        page for page in pages
        if isinstance(page.get("mean_confidence"), (int, float)) and page["mean_confidence"] < 0.82
    ]

    jp_chapters = sorted((output_dir / "04_corrected_jp").glob("chapter_*.jp.md"))
    zh_chapters = sorted((output_dir / "06_translated_zh").glob("chapter_*.zh.md"))
    zh_by_name = {path.name.replace(".zh.md", ""): path for path in zh_chapters}
    chapter_rows: list[dict[str, Any]] = []
    for jp in jp_chapters:
        key = jp.name.replace(".jp.md", "")
        zh = zh_by_name.get(key)
        row = {"chapter": key, "jp": file_stats(jp), "zh": file_stats(zh) if zh else {"exists": False}}
        chapter_rows.append(row)

    lines = [
        "# Agent 自审查报告",
        "",
        "## 总览",
        "",
        f"- 页面总数：`{manifest.get('page_count', len(pages))}`",
        f"- OCR 阻断页：`{len(blockers)}`",
        f"- 低置信度页：`{len(low_conf)}`",
        f"- 日文章节文件：`{len(jp_chapters)}`",
        f"- 中文译文章节文件：`{len(zh_chapters)}`",
        (
            f"- \u7ffb\u8bd1\u5206\u5757\u5ba1\u8ba1\uff1apass \u0060{translation_counts['pass']}\u0060 / "
            f"warn \u0060{translation_counts['warn']}\u0060 / "
            f"review \u0060{translation_counts['review']}\u0060 / "
            f"fail \u0060{translation_counts['fail']}\u0060"
        ),
        "",
    ]
    if blockers:
        lines.extend(["## OCR 阻断页", ""])
        for page in blockers:
            lines.append(
                f"- page `{int(page.get('index', 0)):04d}` | conf=`{page.get('mean_confidence')}` | "
                f"status=`{page.get('ocr_retry_status')}` | `{page.get('file')}`"
            )
        lines.append("")
    lines.extend(["## 章节翻译检查", ""])
    if not chapter_rows:
        lines.append("- 未找到章节文件。")
    for row in chapter_rows:
        jp = row["jp"]
        zh = row["zh"]
        status = "OK" if zh.get("exists") and zh.get("chars", 0) > 0 else "MISSING"
        kana_warn = ""
        if zh.get("kana_count", 0) > 25:
            kana_warn = f"，译文中假名较多 `{zh.get('kana_count')}`，需检查是否漏译/混入原文"
        ocr_warn = ""
        if zh.get("ocr_note_count", 0):
            ocr_warn = f"，OCR疑问 `{zh.get('ocr_note_count')}`"
        lines.append(
            f"- `{row['chapter']}`: {status} | JP chars `{jp.get('chars')}` | "
            f"ZH chars `{zh.get('chars', 0)}`{kana_warn}{ocr_warn}"
        )
    lines.extend(
        [
            "",
            "## 结论",
            "",
        ]
    )
    if blockers:
        lines.append("- 仍存在 OCR 阻断页。除非用户明确接受风险，否则不应把这些页视为最终可发布文本。")
    else:
        lines.append("- 未发现 OCR 阻断页。")
    missing_zh = [row for row in chapter_rows if not row["zh"].get("exists")]
    if missing_zh:
        lines.append(f"- 仍有 `{len(missing_zh)}` 个章节缺少译文。")
    else:
        lines.append("- 章节译文文件齐全。")

    if translation_counts["fail"] or translation_counts["review"]:
        lines.append(
            f"- \u7ffb\u8bd1\u5206\u5757\u4ecd\u6709 \u0060{translation_counts['fail']}\u0060 \u4e2a\u786c\u9519\u8bef\u3001"
            f"\u0060{translation_counts['review']}\u0060 \u4e2a\u5f85\u6a21\u578b\u590d\u6838\u9879\uff0c\u4e0d\u5e94\u8fdb\u5165\u6392\u7248\u3002"
        )
    elif translation_rows:
        lines.append("- \u7ffb\u8bd1\u5206\u5757\u672a\u53d1\u73b0\u786c\u9519\u8bef\u6216\u5f85\u6a21\u578b\u590d\u6838\u9879\u3002")
    report = review_dir / "agent_self_review.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (review_dir / "agent_self_review.json").write_text(
        json.dumps(
            {
                "blockers": blockers,
                "low_confidence_pages": low_conf,
                "chapters": chapter_rows,
                "translation_chunk_audit": {
                    "counts": translation_counts,
                    "rows": translation_rows,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(report)


if __name__ == "__main__":
    main()

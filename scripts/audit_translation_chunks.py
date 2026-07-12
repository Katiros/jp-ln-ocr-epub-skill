#!/usr/bin/env python3
"""Deterministically audit translated chunks for leakage, loss, and OCR notes."""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any


KANA_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30f4\u30fc]")
OCR_NOTE_RE = re.compile(r"\[OCR\u7591\u95ee[^\]]*\]")
PAGE_RE = re.compile(r"<!--\s*page\s+\d+\s*-->")
META_RE = re.compile(r"(\u4f60\u7684\u4e2d\u6587\u7ffb\u8bd1\u6574\u4f53|\u4e3a\u4e86\u8fdb\u4e00\u6b65\u63d0\u5347\u8bd1\u6587|\u4f18\u5316\u5efa\u8bae\u7a3f|\u4e3b\u8981\u4fee\u6539\u70b9\u8bf4\u660e|\u5e0c\u671b\u8fd9\u4e9b\u5efa\u8bae|\u6839\u636e.{0,24}OCR|\u4ee5\u4e0b\u662f.{0,24}\u7ffb\u8bd1|\u5982\u679c\u4f60\u9700\u8981|\u82e5\u6709\u5177\u4f53\u5377\u6570\u9700\u6c42|\u4e0a\u8ff0\u7ffb\u8bd1\u5df2|\u6211\u53ef\u4ee5\u8fdb\u4e00\u6b65\u534f\u52a9)", re.I)

FIELDS = [
    "chapter",
    "chunk",
    "status",
    "flags",
    "source_chars",
    "translation_chars",
    "length_ratio",
    "kana_count",
    "kana_ratio",
    "copied_source_lines",
    "source_page_markers",
    "translation_page_markers",
    "ocr_notes",
]


def meaningful_lines(text: str) -> list[str]:
    result: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if len(line) < 8 or line.startswith("<!--") or line.startswith("#"):
            continue
        if len(KANA_RE.findall(line)) < 4:
            continue
        result.append(re.sub(r"\s+", "", line))
    return result


def audit_pair(source: str, translation: str) -> dict[str, Any]:
    source_compact = re.sub(r"\s+", "", source)
    translation_compact = re.sub(r"\s+", "", translation)
    copied = [line for line in meaningful_lines(source) if line in translation_compact]
    kana_count = len(KANA_RE.findall(translation))
    length_ratio = len(translation_compact) / max(1, len(source_compact))
    kana_ratio = kana_count / max(1, len(translation_compact))
    source_pages = len(PAGE_RE.findall(source))
    translation_pages = len(PAGE_RE.findall(translation))
    ocr_notes = len(OCR_NOTE_RE.findall(translation))
    hard_flags: list[str] = []
    meta_count = len(META_RE.findall(translation))
    review_flags: list[str] = []
    if len(copied) >= 2 or any(len(line) >= 80 for line in copied):
        hard_flags.append("source_lines_copied")
    if kana_count > max(35, round(len(translation_compact) * 0.012)):
        hard_flags.append("excessive_japanese_leakage")
    if length_ratio < 0.45:
        hard_flags.append("translation_too_short")
    if length_ratio > 2.2:
        hard_flags.append("translation_too_long")
    if meta_count:
        hard_flags.append("model_meta_commentary")
    if source_pages != translation_pages:
        review_flags.append("page_markers_changed")
    if ocr_notes:
        review_flags.append("ocr_questions")
    status = "fail" if hard_flags else "review" if ocr_notes else "warn" if review_flags else "pass"
    return {
        "status": status,
        "flags": ";".join(hard_flags + review_flags),
        "source_chars": len(source_compact),
        "translation_chars": len(translation_compact),
        "length_ratio": round(length_ratio, 4),
        "kana_count": kana_count,
        "kana_ratio": round(kana_ratio, 4),
        "copied_source_lines": len(copied),
        "source_page_markers": source_pages,
        "translation_page_markers": translation_pages,
        "ocr_notes": ocr_notes,
    }


def audit_tree(chunk_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not chunk_root.exists():
        return rows
    for chapter_dir in sorted(path for path in chunk_root.iterdir() if path.is_dir()):
        for source_path in sorted(chapter_dir.glob("chunk_*.jp.md")):
            translation_path = source_path.with_name(source_path.name.replace(".jp.md", ".zh.md"))
            if not translation_path.exists():
                rows.append(
                    {
                        "chapter": chapter_dir.name,
                        "chunk": source_path.stem.replace(".jp", ""),
                        "status": "fail",
                        "flags": "missing_translation",
                    }
                )
                continue
            row = audit_pair(
                source_path.read_text(encoding="utf-8"),
                translation_path.read_text(encoding="utf-8"),
            )
            row.update({"chapter": chapter_dir.name, "chunk": source_path.stem.replace(".jp", "")})
            rows.append(row)
    return rows


def write_reports(rows: list[dict[str, Any]], csv_path: Path, md_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in FIELDS} for row in rows)
    counts = {status: sum(row.get("status") == status for row in rows) for status in ("pass", "warn", "review", "fail")}
    lines = [
        "# \u7ffb\u8bd1 Chunk \u81ea\u52a8\u5ba1\u67e5",
        "",
        f"- \u603b\u6570: {len(rows)}",
        f"- \u901a\u8fc7: {counts['pass']}",
        f"- \u9700\u6a21\u578b\u590d\u6838: {counts['review']}",
        f"- \u8ffd\u6eaf\u8b66\u544a: {counts['warn']}",
        f"- \u786c\u9519\u8bef: {counts['fail']}",
        "",
        "## \u975e\u901a\u8fc7\u9879",
        "",
    ]
    flagged = [row for row in rows if row.get("status") != "pass"]
    if not flagged:
        lines.append("- \u65e0")
    for row in flagged:
        lines.append(
            f"- {row['chapter']}/{row['chunk']} | {row['status']} | {row.get('flags', '')} | "
            f"len={row.get('length_ratio', '')} kana={row.get('kana_count', '')}"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit translated chunk files")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    rows = audit_tree(output_dir / "06_translated_zh" / "chunks")
    review_dir = output_dir / "08_review"
    write_reports(rows, review_dir / "translation_chunk_audit.csv", review_dir / "translation_chunk_audit.md")
    print(json.dumps({status: sum(row.get("status") == status for row in rows) for status in ("pass", "warn", "review", "fail")}))


if __name__ == "__main__":
    main()

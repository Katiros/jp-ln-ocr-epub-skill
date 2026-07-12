#!/usr/bin/env python3
"""Remove model chat wrappers while preserving translated prose."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any

from audit_translation_chunks import META_RE, audit_pair, audit_tree, write_reports


EXTRA_META_RE = re.compile(r"(\u8fd9\u6bb5\u6587\u5b57\u663e\u7136\u662f|\u6587\u4e2d.{0,30}\u5373|\u5982\u679c\u9700\u8981\u66f4\u7cbe\u786e|\u6ce8\u610f\uff1aOCR\u4e2d\u90e8\u5206|\u6ce8\uff1aOCR\u4e2d\u90e8\u5206|\u6574\u4f53\u7ffb\u8bd1\u5f97\u975e\u5e38|\u671f\u5f85\u770b\u5230\u66f4\u591a\u4f5c\u54c1)", re.I)


def hard_failure(metrics: dict[str, Any]) -> bool:
    flags = set(str(metrics.get("flags", "")).split(";"))
    return bool(
        flags
        & {
            "source_lines_copied",
            "excessive_japanese_leakage",
            "translation_too_short",
            "translation_too_long",
            "model_meta_commentary",
        }
    )


def sanitize(text: str) -> str:
    lines = text.splitlines()
    for marker in ("### \u4f18\u5316\u5efa\u8bae\u7a3f", "## \u4f18\u5316\u5efa\u8bae\u7a3f"):
        if marker in lines:
            start = lines.index(marker) + 1
            end = next((i for i in range(start, len(lines)) if lines[i].strip() == "---"), len(lines))
            lines = lines[start:end]
            break
    paragraphs = re.split(r"\n\s*\n", "\n".join(lines))
    kept: list[str] = []
    for paragraph in paragraphs:
        stripped = paragraph.strip()
        if not stripped:
            continue
        compact = re.sub(r"\s+", "", stripped)
        if META_RE.search(compact) or EXTRA_META_RE.search(compact):
            continue
        if stripped.startswith("###") and any(word in stripped for word in ("\u7ffb\u8bd1", "\u8bf4\u660e", "\u5efa\u8bae")):
            continue
        cleaned_lines = [re.sub(r"^>\s?", "", line) for line in stripped.splitlines()]
        kept.append("\n".join(cleaned_lines).strip())
    return "\n\n".join(kept).rstrip() + "\n"


def reassemble(chunk_root: Path, translation_dir: Path) -> None:
    for chapter_dir in sorted(path for path in chunk_root.iterdir() if path.is_dir()):
        parts = [path.read_text(encoding="utf-8").strip() for path in sorted(chapter_dir.glob("chunk_*.zh.md"))]
        if parts:
            (translation_dir / f"{chapter_dir.name}.zh.md").write_text(
                "\n\n".join(parts).rstrip() + "\n",
                encoding="utf-8",
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Sanitize model wrappers from translated chunks")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    translation_dir = output_dir / "06_translated_zh"
    chunk_root = translation_dir / "chunks"
    history_root = translation_dir / "review_history"
    results: list[dict[str, Any]] = []

    for chapter_dir in sorted(path for path in chunk_root.iterdir() if path.is_dir()):
        for translation_path in sorted(chapter_dir.glob("chunk_*.zh.md")):
            current = translation_path.read_text(encoding="utf-8")
            if not (META_RE.search(current) or EXTRA_META_RE.search(current)):
                continue
            source_path = translation_path.with_name(translation_path.name.replace(".zh.md", ".jp.md"))
            source = source_path.read_text(encoding="utf-8")
            candidates: list[tuple[str, str]] = [("sanitized_current", sanitize(current))]
            backup = history_root / chapter_dir.name / translation_path.name.replace(".zh.md", ".before_review.md")
            if backup.exists():
                candidates.append(("pre_review_backup", backup.read_text(encoding="utf-8")))
            valid: list[tuple[float, str, str, dict[str, Any]]] = []
            for name, candidate in candidates:
                metrics = audit_pair(source, candidate)
                if hard_failure(metrics):
                    continue
                score = abs(float(metrics.get("length_ratio", 1.0)) - 1.0)
                if name == "pre_review_backup" and current.lstrip().startswith("??????"):
                    score -= 0.25
                valid.append((score, name, candidate, metrics))
            if not valid:
                results.append({"chapter": chapter_dir.name, "chunk": translation_path.name, "status": "unresolved"})
                continue
            _, strategy, chosen, metrics = min(valid, key=lambda item: item[0])
            backup_dir = history_root / chapter_dir.name
            backup_dir.mkdir(parents=True, exist_ok=True)
            before = backup_dir / translation_path.name.replace(".zh.md", ".before_sanitize.md")
            if not before.exists():
                shutil.copyfile(translation_path, before)
            translation_path.write_text(chosen, encoding="utf-8")
            results.append(
                {
                    "chapter": chapter_dir.name,
                    "chunk": translation_path.name,
                    "status": "sanitized",
                    "strategy": strategy,
                    "after": metrics,
                }
            )
            print(f"Sanitized {chapter_dir.name}/{translation_path.name} via {strategy}")

    reassemble(chunk_root, translation_dir)
    rows = audit_tree(chunk_root)
    review_dir = output_dir / "08_review"
    write_reports(rows, review_dir / "translation_chunk_audit.csv", review_dir / "translation_chunk_audit.md")
    (review_dir / "translation_sanitize.json").write_text(
        json.dumps({"results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    unresolved = [item for item in results if item["status"] == "unresolved"]
    if unresolved:
        raise SystemExit(f"Unresolved model wrappers: {len(unresolved)}")


if __name__ == "__main__":
    main()

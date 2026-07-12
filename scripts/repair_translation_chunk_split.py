#!/usr/bin/env python3
"""Repair one difficult translation chunk by translating smaller subchunks."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from audit_translation_chunks import audit_pair, audit_tree, write_reports
from review_translation_chunks import call_model, filter_glossary, hard_failure, strip_fence
from translate_chapters_deepseek import build_chunks


def reassemble_chapter(chapter_dir: Path, output_dir: Path) -> None:
    parts = [path.read_text(encoding="utf-8").strip() for path in sorted(chapter_dir.glob("chunk_*.zh.md"))]
    (output_dir / f"{chapter_dir.name}.zh.md").write_text(
        "\n\n".join(parts).rstrip() + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Repair a translation chunk in smaller segments")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--glossary", required=True)
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--chunk", required=True)
    parser.add_argument("--model", default="deepseek-v4-flash")
    parser.add_argument("--max-japanese-chars", type=int, default=600)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"Missing API key env var: {args.api_key_env}")

    output_dir = Path(args.output_dir)
    translation_dir = output_dir / "06_translated_zh"
    chapter_dir = translation_dir / "chunks" / args.chapter
    source_path = chapter_dir / f"{args.chunk}.jp.md"
    translation_path = chapter_dir / f"{args.chunk}.zh.md"
    source = source_path.read_text(encoding="utf-8")
    glossary = Path(args.glossary).read_text(encoding="utf-8")
    segments = build_chunks(source, args.max_japanese_chars)
    segment_dir = chapter_dir / f"{args.chunk}_repair_segments"
    segment_dir.mkdir(parents=True, exist_ok=True)
    translated: list[str] = []

    for index, segment in enumerate(segments, start=1):
        source_segment = segment_dir / f"segment_{index:03d}.jp.md"
        output_segment = segment_dir / f"segment_{index:03d}.zh.md"
        source_segment.write_text(segment, encoding="utf-8")
        if output_segment.exists():
            candidate = output_segment.read_text(encoding="utf-8")
            if not hard_failure(audit_pair(segment, candidate)):
                translated.append(candidate.strip())
                continue
        prompt = f"""# Relevant glossary
{filter_glossary(glossary, segment)}

# Previous Chinese context
{translated[-1][-800:] if translated else ""}

# Japanese OCR source
{segment}

Translate every source paragraph into Simplified Chinese. Output the complete Chinese translation only. Never copy Japanese narrative prose, summarize, or add explanatory commentary.
"""
        accepted = False
        attempts = []
        for attempt in range(1, 4):
            try:
                candidate = strip_fence(call_model(
                    "https://api.deepseek.com/chat/completions",
                    api_key,
                    args.model,
                    prompt,
                ))
                metrics = audit_pair(segment, candidate)
                attempts.append({"attempt": attempt, "metrics": metrics})
                if not hard_failure(metrics):
                    output_segment.write_text(candidate, encoding="utf-8")
                    translated.append(candidate.strip())
                    accepted = True
                    print(f"Translated repair segment {index}/{len(segments)}")
                    break
                prompt += "\nThe prior output still failed for copied Japanese, model commentary, or abnormal length. Translate every sentence again and output Chinese prose only."
            except Exception as exc:
                attempts.append({"attempt": attempt, "error": str(exc)})
        (segment_dir / f"segment_{index:03d}.json").write_text(
            json.dumps({"attempts": attempts}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if not accepted:
            raise SystemExit(f"Unable to repair segment {index}")

    combined = "\n\n".join(translated).rstrip() + "\n"
    final_metrics = audit_pair(source, combined)
    if hard_failure(final_metrics):
        raise SystemExit(f"Combined repair failed audit: {final_metrics}")

    history = translation_dir / "review_history" / args.chapter
    history.mkdir(parents=True, exist_ok=True)
    backup = history / f"{args.chunk}.before_split_repair.md"
    if not backup.exists() and translation_path.exists():
        shutil.copyfile(translation_path, backup)
    translation_path.write_text(combined, encoding="utf-8")
    (chapter_dir / f"{args.chunk}.review.json").write_text(
        json.dumps(
            {
                "chapter": args.chapter,
                "chunk": args.chunk,
                "model": args.model,
                "strategy": "split_repair",
                "segments": len(segments),
                "after": final_metrics,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reassemble_chapter(chapter_dir, translation_dir)
    rows = audit_tree(translation_dir / "chunks")
    review_dir = output_dir / "08_review"
    write_reports(rows, review_dir / "translation_chunk_audit.csv", review_dir / "translation_chunk_audit.md")
    print(json.dumps(final_metrics, ensure_ascii=False))


if __name__ == "__main__":
    main()

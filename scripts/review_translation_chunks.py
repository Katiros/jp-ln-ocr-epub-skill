#!/usr/bin/env python3
"""Review and repair flagged translation chunks with a quality model."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from audit_translation_chunks import audit_pair, audit_tree, write_reports


DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"
REVIEW_SYSTEM = "You are a senior Japanese-to-Simplified-Chinese light-novel translation reviewer for A Certain Magical Index, Genesis Testament volume 13. Return only the complete revised Chinese Markdown. Translate every source paragraph; never copy Japanese narrative prose. Preserve headings and page-marker comments. Fix omissions, mistranslations, duplication, and obvious OCR corruption without inventing plot. Follow the supplied glossary. Keep a short [OCR question] marker only when context cannot resolve the source. Do not add review notes, explanations, praise, prefaces, summaries, or code fences."


def call_model(endpoint: str, api_key: str, model: str, prompt: str, retries: int = 3) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": REVIEW_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error = ""
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as exc:
            last_error = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_error = str(exc)
        if attempt < retries:
            time.sleep(10 * attempt)
    raise RuntimeError(last_error)


def plain_term(left: str) -> str:
    left = re.sub(r"<rt>.*?</rt>", "", left)
    left = re.sub(r"<[^>]+>", "", left)
    left = re.sub(r"\s*\([^()]+\)$", "", left)
    return left.strip()


def filter_glossary(glossary: str, source: str, max_entries: int = 240) -> str:
    matches: list[str] = []
    for raw in glossary.splitlines():
        line = raw.strip()
        if "\u2192" not in line:
            continue
        term = plain_term(line.split("\u2192", 1)[0].strip())
        if len(term) >= 2 and term in source:
            matches.append(line)
            if len(matches) >= max_entries:
                break
    return "\n".join(matches)


def strip_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("~~~"):
        text = re.sub(r"^~~~(?:markdown|md)?\s*", "", text)
        text = re.sub(r"\s*~~~$", "", text)
    return text.strip() + "\n"


def hard_failure(metrics: dict[str, Any]) -> bool:
    flags = set(str(metrics.get("flags", "")).split(";"))
    return bool(
        flags
        & {
            "source_lines_copied",
            "excessive_japanese_leakage",
            "translation_too_short",
            "translation_too_long",
            "missing_translation",
            "model_meta_commentary",
        }
    )


def read_audit(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def neighbor_text(chapter_dir: Path, index: int, suffix: str, before: bool) -> str:
    target = index - 1 if before else index + 1
    if target <= 0:
        return ""
    path = chapter_dir / f"chunk_{target:04d}.{suffix}.md"
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    return text[-1200:] if before else text[:1200]


def reassemble_chapters(chunk_root: Path, output_dir: Path) -> None:
    for chapter_dir in sorted(path for path in chunk_root.iterdir() if path.is_dir()):
        parts = [path.read_text(encoding="utf-8").strip() for path in sorted(chapter_dir.glob("chunk_*.zh.md"))]
        if parts:
            (output_dir / f"{chapter_dir.name}.zh.md").write_text(
                "\n\n".join(parts).rstrip() + "\n",
                encoding="utf-8",
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Review flagged translation chunks")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--glossary", required=True)
    parser.add_argument("--model", default="deepseek-v4-pro")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    parser.add_argument("--only-hard-failures", action="store_true")
    parser.add_argument("--overwrite-reviewed", action="store_true")
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"Missing API key env var: {args.api_key_env}")

    output_dir = Path(args.output_dir)
    translation_dir = output_dir / "06_translated_zh"
    chunk_root = translation_dir / "chunks"
    review_dir = output_dir / "08_review"
    audit_path = review_dir / "translation_chunk_audit.csv"
    glossary = Path(args.glossary).read_text(encoding="utf-8")
    rows = read_audit(audit_path)
    targets = [
        row
        for row in rows
        if row.get("status") == "fail"
        or (not args.only_hard_failures and "ocr_questions" in row.get("flags", ""))
    ]
    history_root = translation_dir / "review_history"
    results: list[dict[str, Any]] = []

    for row in targets:
        chapter = row["chapter"]
        chunk_name = row["chunk"]
        index = int(chunk_name.rsplit("_", 1)[1])
        chapter_dir = chunk_root / chapter
        source_path = chapter_dir / f"{chunk_name}.jp.md"
        translation_path = chapter_dir / f"{chunk_name}.zh.md"
        reviewed_marker = chapter_dir / f"{chunk_name}.review.json"
        if reviewed_marker.exists() and not args.overwrite_reviewed:
            results.append({"chapter": chapter, "chunk": chunk_name, "status": "cached_review"})
            continue

        source = source_path.read_text(encoding="utf-8")
        draft = translation_path.read_text(encoding="utf-8") if translation_path.exists() else ""
        chunk_glossary = filter_glossary(glossary, source)
        prompt = f"""# Relevant glossary
{chunk_glossary}

# Previous Chinese context
{neighbor_text(chapter_dir, index, "zh", True)}

# Current Japanese OCR source
{source}

# Existing Chinese draft
{draft}

# Next Japanese context
{neighbor_text(chapter_dir, index, "jp", False)}

Return the complete revised Simplified Chinese translation only.
"""
        accepted = False
        best = draft
        before_metrics = audit_pair(source, draft)
        attempts: list[dict[str, Any]] = []
        for attempt in range(1, 3):
            try:
                candidate = strip_fence(call_model(args.endpoint, api_key, args.model, prompt))
                metrics = audit_pair(source, candidate)
                attempts.append({"attempt": attempt, "metrics": metrics})
                if not hard_failure(metrics):
                    best = candidate
                    accepted = True
                    break
                prompt += "\n\nThe previous revision still failed automatic checks for copied Japanese prose, model commentary, or abnormal length. Translate every paragraph again and output Chinese prose only."
            except Exception as exc:
                attempts.append({"attempt": attempt, "error": str(exc)})

        if accepted:
            backup_dir = history_root / chapter
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{chunk_name}.before_review.md"
            if not backup.exists() and translation_path.exists():
                shutil.copyfile(translation_path, backup)
            translation_path.write_text(best, encoding="utf-8")
            after_metrics = audit_pair(source, best)
            marker = {
                "chapter": chapter,
                "chunk": chunk_name,
                "model": args.model,
                "before": before_metrics,
                "after": after_metrics,
                "attempts": attempts,
            }
            reviewed_marker.write_text(json.dumps(marker, ensure_ascii=False, indent=2), encoding="utf-8")
            results.append({"chapter": chapter, "chunk": chunk_name, "status": "revised", "after": after_metrics})
            print(f"Revised {chapter}/{chunk_name}")
        else:
            results.append({"chapter": chapter, "chunk": chunk_name, "status": "unresolved", "attempts": attempts})
            print(f"UNRESOLVED {chapter}/{chunk_name}")

    reassemble_chapters(chunk_root, translation_dir)
    audit_rows = audit_tree(chunk_root)
    write_reports(audit_rows, review_dir / "translation_chunk_audit.csv", review_dir / "translation_chunk_audit.md")
    (review_dir / "translation_model_review.json").write_text(
        json.dumps({"results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = ["# \u7ffb\u8bd1\u6a21\u578b\u4e8c\u6b21\u5ba1\u6821", ""]
    for item in results:
        lines.append(f"- {item['chapter']}/{item['chunk']}: {item['status']}")
    (review_dir / "translation_model_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    unresolved = [item for item in results if item["status"] == "unresolved"]
    if unresolved:
        raise SystemExit(f"Unresolved translation chunks: {len(unresolved)}")


if __name__ == "__main__":
    main()

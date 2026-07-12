#!/usr/bin/env python3
"""Align existing Japanese and Chinese chunk units without retranslating text."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"
MODEL_DEFAULT = "deepseek-v4-pro"
PAGE_MARKER = re.compile(r"^<!--\s*page\s+\d+\s*-->$")
HEADING = re.compile(r"^#{1,6}\s+")
TITLE_UNIT = re.compile(
    r"^(?:序章|終章|终章|第[一二三四五六七八九十百0-9]+章|プロローグ|エピローグ)"
)
ALIGNMENT_VERSION = "2026-07-12-v1"
SYSTEM_PROMPT = """You align an existing Japanese light-novel OCR source with its existing Simplified-Chinese translation.
Return JSON only. Do not translate, rewrite, correct, quote, or repeat either text.
Create monotonic groups mapping Japanese unit IDs to Chinese unit IDs.
Every Japanese ID and every Chinese ID must appear exactly once and in original order.
A group may contain one or more adjacent IDs on either side.
Use semantic correspondence, not character-count equality.
Japanese units are OCR visual lines, not sentences. A sentence is often broken across two or more Japanese IDs.
Merge such Japanese line-wrap fragments into the same pair before aligning them to a complete Chinese sentence.
Never pair the first half of a wrapped Japanese sentence with a complete Chinese sentence while shifting its continuation to the next Chinese sentence.
Chinese units are usually natural translated sentences, but a sentence can also span adjacent Chinese IDs near page boundaries.
Output schema: {"pairs":[{"jp":[1,2],"zh":[1]}]}.
Do not add Markdown fences or commentary."""


def extract_units(text: str) -> list[str]:
    units: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or PAGE_MARKER.match(line) or HEADING.match(line):
            continue
        units.append(line)
    return units


def strip_leading_title_units(units: list[str]) -> list[str]:
    """Drop duplicated plain-text chapter titles already represented by Markdown headings."""
    start = 0
    for unit in units[:3]:
        compact = re.sub(r"\s+", "", unit)
        latin = sum(char.isascii() and (char.isalpha() or char in "._,-&") for char in compact)
        latin_ratio = latin / max(1, len(compact))
        if TITLE_UNIT.match(compact) or (len(compact) <= 80 and latin_ratio >= 0.75):
            start += 1
            continue
        break
    return units[start:]


def numbered(units: list[str], prefix: str) -> str:
    return "\n".join(f"[{prefix}{index:03d}] {text}" for index, text in enumerate(units, 1))


def fingerprint(jp_units: list[str], zh_units: list[str], model: str) -> str:
    payload = json.dumps(
        {
            "version": ALIGNMENT_VERSION,
            "model": model,
            "jp": jp_units,
            "zh": zh_units,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def call_model(
    endpoint: str,
    api_key: str,
    model: str,
    prompt: str,
    retries: int,
    system_prompt: str = SYSTEM_PROMPT,
) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "max_tokens": 1600,
        "thinking": {"type": "disabled"},
        "response_format": {"type": "json_object"},
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error = ""
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as exc:
            last_error = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
        if attempt < retries:
            time.sleep(8 * attempt)
    raise RuntimeError(last_error)


def parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = chr(96) * 3
    if cleaned.startswith(fence):
        cleaned = cleaned[len(fence) :].lstrip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].lstrip()
    if cleaned.endswith(fence):
        cleaned = cleaned[: -len(fence)].rstrip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError("alignment response does not contain a JSON object")
    return json.loads(cleaned[start : end + 1])


def validate_pairs(
    data: dict[str, Any],
    jp_count: int,
    zh_count: int,
) -> list[dict[str, list[int]]]:
    raw_pairs = data.get("pairs")
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError("alignment pairs are missing")
    pairs: list[dict[str, list[int]]] = []
    used_jp: list[int] = []
    used_zh: list[int] = []
    for item in raw_pairs:
        if not isinstance(item, dict):
            raise ValueError("alignment pair is not an object")
        jp = item.get("jp", [])
        zh = item.get("zh", [])
        if not isinstance(jp, list) or not isinstance(zh, list) or not jp or not zh:
            raise ValueError("each alignment pair must use both languages")
        jp_ids = [int(value) for value in jp]
        zh_ids = [int(value) for value in zh]
        if len(jp_ids) > 32 or len(zh_ids) > 32:
            raise ValueError("alignment group is implausibly large")
        used_jp.extend(jp_ids)
        used_zh.extend(zh_ids)
        pairs.append({"jp": jp_ids, "zh": zh_ids})
    if used_jp != list(range(1, jp_count + 1)):
        raise ValueError("Japanese IDs are missing, duplicated, or out of order")
    if used_zh != list(range(1, zh_count + 1)):
        raise ValueError("Chinese IDs are missing, duplicated, or out of order")
    return pairs


def materialize_pairs(
    pairs: list[dict[str, list[int]]],
    jp_units: list[str],
    zh_units: list[str],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, pair in enumerate(pairs, 1):
        result.append(
            {
                "index": index,
                "jp_ids": pair["jp"],
                "zh_ids": pair["zh"],
                "jp": "".join(jp_units[item - 1] for item in pair["jp"]),
                "zh": "".join(zh_units[item - 1] for item in pair["zh"]),
            }
        )
    return result


def align_chunk(
    source_path: Path,
    translation_path: Path,
    output_path: Path,
    api_key: str,
    endpoint: str,
    model: str,
    retries: int,
    overwrite: bool,
) -> dict[str, Any]:
    jp_units = strip_leading_title_units(extract_units(source_path.read_text(encoding="utf-8")))
    zh_units = strip_leading_title_units(extract_units(translation_path.read_text(encoding="utf-8")))
    if not jp_units or not zh_units:
        raise ValueError(f"empty alignment input: {source_path}")
    digest = fingerprint(jp_units, zh_units, model)
    if output_path.exists() and not overwrite:
        cached = json.loads(output_path.read_text(encoding="utf-8"))
        if cached.get("fingerprint") == digest:
            cached_pairs = validate_pairs(cached, len(jp_units), len(zh_units))
            cached["large_groups"] = [
                index
                for index, pair in enumerate(cached_pairs, 1)
                if len(pair["jp"]) > 8 or len(pair["zh"]) > 8
            ]
            output_path.write_text(
                json.dumps(cached, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return cached

    prompt = f"""# Japanese units
{numbered(jp_units, "J")}

# Existing Chinese translation units
{numbered(zh_units, "C")}

Return the monotonic ID mapping as JSON only."""
    last_error = ""
    for _attempt in range(1, 4):
        try:
            response = call_model(endpoint, api_key, model, prompt, retries)
            parsed = parse_json(response)
            pairs = validate_pairs(parsed, len(jp_units), len(zh_units))
            result = {
                "version": ALIGNMENT_VERSION,
                "model": model,
                "fingerprint": digest,
                "source": str(source_path),
                "translation": str(translation_path),
                "jp_units": len(jp_units),
                "zh_units": len(zh_units),
                "pairs": pairs,
                "large_groups": [
                    index
                    for index, pair in enumerate(pairs, 1)
                    if len(pair["jp"]) > 8 or len(pair["zh"]) > 8
                ],
                "materialized": materialize_pairs(pairs, jp_units, zh_units),
            }
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(result, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return result
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            prompt += (
                "\n\nYour previous response failed validation: "
                + last_error
                + ". Return a corrected JSON mapping using every ID exactly once."
            )
    raise RuntimeError(f"unable to align {source_path}: {last_error}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Align existing bilingual translation chunks")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--model", default=MODEL_DEFAULT)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--chapter", help="Optional chapter number or chapter_XX name")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"Missing API key env var: {args.api_key_env}")

    output_dir = Path(args.output_dir)
    chunk_root = output_dir / "06_translated_zh" / "chunks"
    alignment_root = output_dir / "07_bilingual" / "sentence_alignment"
    summaries: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    target_chapter = None
    if args.chapter:
        target_chapter = (
            f"chapter_{int(args.chapter):02d}" if str(args.chapter).isdigit() else str(args.chapter)
        )

    tasks: list[tuple[str, Path, Path, Path]] = []
    for chapter_dir in sorted(path for path in chunk_root.iterdir() if path.is_dir()):
        if target_chapter and chapter_dir.name != target_chapter:
            continue
        for source_path in sorted(chapter_dir.glob("chunk_*.jp.md")):
            translation_path = source_path.with_name(source_path.name.replace(".jp.md", ".zh.md"))
            if not translation_path.exists():
                failures.append({"chunk": str(source_path), "error": "missing translation"})
                continue
            output_path = (
                alignment_root
                / chapter_dir.name
                / source_path.name.replace(".jp.md", ".alignment.json")
            )
            tasks.append((chapter_dir.name, source_path, translation_path, output_path))

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_tasks = {
            executor.submit(
                align_chunk,
                source_path,
                translation_path,
                output_path,
                api_key,
                args.endpoint,
                args.model,
                args.retries,
                args.overwrite,
            ): (chapter_name, source_path, output_path)
            for chapter_name, source_path, translation_path, output_path in tasks
        }
        for future in as_completed(future_tasks):
            chapter_name, source_path, output_path = future_tasks[future]
            try:
                result = future.result()
                summaries.append(
                    {
                        "chapter": chapter_name,
                        "chunk": source_path.stem.replace(".jp", ""),
                        "jp_units": result["jp_units"],
                        "zh_units": result["zh_units"],
                        "pairs": len(result["pairs"]),
                        "large_groups": len(result.get("large_groups", [])),
                        "output": str(output_path),
                    }
                )
                print(f"Aligned {chapter_name}/{source_path.stem}", flush=True)
            except Exception as exc:  # noqa: BLE001
                failures.append({"chunk": str(source_path), "error": str(exc)})
                print(f"ERROR {source_path}: {exc}", flush=True)

    summaries.sort(key=lambda item: (item["chapter"], item["chunk"]))

    summary_path = alignment_root / "alignment_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(
            {
                "model": args.model,
                "chunks": summaries,
                "failures": failures,
                "complete": not failures and len(summaries) > 0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if failures:
        raise SystemExit(f"Sentence alignment failed: {len(failures)} chunk(s)")
    print(summary_path)


if __name__ == "__main__":
    main()

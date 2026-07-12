#!/usr/bin/env python3
"""Repair difficult bilingual chunks by recursively aligning semantic subranges."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from align_bilingual_chunks import (
    ALIGNMENT_VERSION,
    DEFAULT_ENDPOINT,
    MODEL_DEFAULT,
    SYSTEM_PROMPT,
    call_model,
    extract_units,
    fingerprint,
    materialize_pairs,
    numbered,
    parse_json,
    strip_leading_title_units,
    validate_pairs,
)


BOUNDARY_SYSTEM = """Choose one semantic split point between monotonic Japanese OCR units and existing Chinese translation units.
Japanese units are visual OCR lines and may be sentence fragments.
Return JSON only in the schema {"jp_end":40,"zh_end":25}.
The left Japanese range must correspond to the left Chinese range, and the right ranges must correspond.
Choose a natural sentence boundary near the middle; never repeat or quote the text."""


def request_boundary(
    jp_units: list[str],
    zh_units: list[str],
    endpoint: str,
    api_key: str,
    model: str,
    retries: int,
) -> tuple[int, int]:
    prompt = f"""# Japanese units
{numbered(jp_units, "J")}

# Chinese units
{numbered(zh_units, "C")}

Choose one semantic boundary. Both ends must be between 1 and their final ID minus 1."""
    response = call_model(
        endpoint,
        api_key,
        model,
        prompt,
        retries,
        system_prompt=BOUNDARY_SYSTEM,
    )
    data = parse_json(response)
    jp_end = int(data["jp_end"])
    zh_end = int(data["zh_end"])
    if not 1 <= jp_end < len(jp_units) or not 1 <= zh_end < len(zh_units):
        raise ValueError("semantic boundary is outside the valid range")
    if not 0.12 <= jp_end / len(jp_units) <= 0.88:
        raise ValueError("Japanese semantic boundary is too close to an edge")
    if not 0.12 <= zh_end / len(zh_units) <= 0.88:
        raise ValueError("Chinese semantic boundary is too close to an edge")
    return jp_end, zh_end


def align_subset(
    jp_units: list[str],
    zh_units: list[str],
    endpoint: str,
    api_key: str,
    model: str,
    retries: int,
) -> list[dict[str, list[int]]]:
    prompt = f"""# Japanese units
{numbered(jp_units, "J")}

# Existing Chinese translation units
{numbered(zh_units, "C")}

Return the complete monotonic ID mapping as JSON only. Every ID must occur exactly once."""
    response = call_model(endpoint, api_key, model, prompt, retries)
    return validate_pairs(parse_json(response), len(jp_units), len(zh_units))


def shifted(
    pairs: list[dict[str, list[int]]],
    jp_offset: int,
    zh_offset: int,
) -> list[dict[str, list[int]]]:
    return [
        {
            "jp": [value + jp_offset for value in pair["jp"]],
            "zh": [value + zh_offset for value in pair["zh"]],
        }
        for pair in pairs
    ]


def recursive_align(
    jp_units: list[str],
    zh_units: list[str],
    endpoint: str,
    api_key: str,
    model: str,
    retries: int,
    depth: int = 0,
) -> tuple[list[dict[str, list[int]]], list[dict[str, int]]]:
    if len(jp_units) == 1 or len(zh_units) == 1:
        return [
            {
                "jp": list(range(1, len(jp_units) + 1)),
                "zh": list(range(1, len(zh_units) + 1)),
            }
        ], []
    if depth >= 7:
        raise RuntimeError("recursive alignment reached maximum depth")
    if len(jp_units) <= 28 and len(zh_units) <= 28:
        try:
            return align_subset(jp_units, zh_units, endpoint, api_key, model, retries), []
        except Exception:
            pass

    try:
        jp_end, zh_end = request_boundary(
            jp_units,
            zh_units,
            endpoint,
            api_key,
            model,
            retries,
        )
    except Exception:
        jp_end = max(1, min(len(jp_units) - 1, len(jp_units) // 2))
        ratio = jp_end / len(jp_units)
        zh_end = max(1, min(len(zh_units) - 1, round(len(zh_units) * ratio)))
    print(
        f"split depth={depth} jp={len(jp_units)}->{jp_end} "
        f"zh={len(zh_units)}->{zh_end}",
        flush=True,
    )

    left, left_splits = recursive_align(
        jp_units[:jp_end],
        zh_units[:zh_end],
        endpoint,
        api_key,
        model,
        retries,
        depth + 1,
    )
    right, right_splits = recursive_align(
        jp_units[jp_end:],
        zh_units[zh_end:],
        endpoint,
        api_key,
        model,
        retries,
        depth + 1,
    )
    combined = left + shifted(right, jp_end, zh_end)
    validate_pairs({"pairs": combined}, len(jp_units), len(zh_units))
    split = {
        "depth": depth,
        "jp_units": len(jp_units),
        "zh_units": len(zh_units),
        "jp_end": jp_end,
        "zh_end": zh_end,
    }
    return combined, [split] + left_splits + right_splits


def repair_chunk(
    output_dir: Path,
    chapter: str,
    chunk: str,
    endpoint: str,
    api_key: str,
    model: str,
    retries: int,
) -> Path:
    chapter_name = f"chapter_{int(chapter):02d}" if chapter.isdigit() else chapter
    chunk_name = f"chunk_{int(chunk):04d}" if chunk.isdigit() else chunk
    chunk_dir = output_dir / "06_translated_zh" / "chunks" / chapter_name
    source_path = chunk_dir / f"{chunk_name}.jp.md"
    translation_path = chunk_dir / f"{chunk_name}.zh.md"
    jp_units = strip_leading_title_units(extract_units(source_path.read_text(encoding="utf-8")))
    zh_units = strip_leading_title_units(extract_units(translation_path.read_text(encoding="utf-8")))
    pairs, splits = recursive_align(
        jp_units,
        zh_units,
        endpoint,
        api_key,
        model,
        retries,
    )
    result = {
        "version": ALIGNMENT_VERSION,
        "model": model,
        "strategy": "recursive_semantic_split",
        "fingerprint": fingerprint(jp_units, zh_units, model),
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
        "splits": splits,
        "materialized": materialize_pairs(pairs, jp_units, zh_units),
    }
    output_path = (
        output_dir
        / "07_bilingual"
        / "sentence_alignment"
        / chapter_name
        / f"{chunk_name}.alignment.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Repair one difficult bilingual alignment")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--chunk", required=True)
    parser.add_argument("--model", default=MODEL_DEFAULT)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()
    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"Missing API key env var: {args.api_key_env}")
    path = repair_chunk(
        Path(args.output_dir),
        str(args.chapter),
        str(args.chunk),
        args.endpoint,
        api_key,
        args.model,
        args.retries,
    )
    print(path)


if __name__ == "__main__":
    main()

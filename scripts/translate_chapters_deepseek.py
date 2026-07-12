#!/usr/bin/env python3
"""Chunked, resumable DeepSeek translation for chapter Markdown files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from audit_translation_chunks import audit_pair
from typing import Any

PROMPT_VERSION = "2026-07-12-v2"

DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"
PAGE_MARKER = re.compile(r"^<!--\s*page\s+\d+\s*-->$")
HEADING = re.compile(r"^#{1,6}\s+")


SYSTEM_PROMPT = """你是专业日文轻小说译者，负责《とある魔術の禁書目録 / 魔禁》创约第13卷的简体中文翻译。

要求：
1. 忠实翻译日文正文，中文自然流畅，保留轻小说对话节奏。
2. 保留 Markdown 标题、页码注释、段落和对话换行。
3. 专名优先参考术语表；术语表只是参考，不要机械替换明显不属于当前上下文的碎片。
4. ruby 注音只用于理解，不要把普通读音注音翻进正文；语义型 ruby 可保留为 <ruby>中文<rt>读法</rt></ruby>。
5. 遇到明显 OCR 缺字、错字或无法确定处，用简短的 [OCR疑问: ...] 标出，不要瞎补剧情。
6. 只输出译文 Markdown，不要输出解释、总结或额外栏目。
"""


def read_optional(path: str | None) -> str:
    if not path:
        return ""
def select_glossary(glossary: str, source: str, limit: int = 240) -> str:
    """Keep only glossary entries whose source term occurs in this chunk."""
    matches: list[tuple[int, str]] = []
    compact_source = re.sub(r"\s+", "", source)
    for raw in glossary.splitlines():
        line = raw.strip()
        if not line or "\u2192" not in line:
            continue
        left = line.split("\u2192", 1)[0].strip()
        term = re.sub(r"<rt>.*?</rt>|</?ruby>", "", left, flags=re.I)
        term = re.sub(r"[\uFF08(][^\uFF08\uFF09()]{1,32}[\uFF09)]$", "", term).strip()
        term = re.sub(r"\s+", "", term)
        if len(term) >= 2 and term in compact_source:
            matches.append((len(term), line))
    matches.sort(key=lambda item: (-item[0], item[1]))
    return "\n".join(line for _, line in matches[:limit])


def make_fingerprint(source: str, glossary: str, model: str) -> str:
    payload = "\0".join((PROMPT_VERSION, model, source, glossary))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_meta(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else ""


def japanese_len(text: str) -> int:
    return len(re.findall(r"[ぁ-んァ-ヴー一-龯々]", text))


def split_units(text: str) -> list[str]:
    lines = text.splitlines()
    units: list[str] = []
    buf: list[str] = []
    for line in lines:
        if PAGE_MARKER.match(line.strip()) or HEADING.match(line.strip()):
            if buf:
                units.append("\n".join(buf).strip())
                buf = []
            units.append(line)
            continue
        if not line.strip():
            if buf:
                units.append("\n".join(buf).strip())
                buf = []
            continue
        buf.append(line)
    if buf:
        units.append("\n".join(buf).strip())
    return [unit for unit in units if unit.strip()]


def build_chunks(text: str, max_chars: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for unit in split_units(text):
        unit_len = max(1, japanese_len(unit))
        if current and current_len + unit_len > max_chars:
            chunks.append("\n\n".join(current).strip())
            current = []
            current_len = 0
        current.append(unit)
        current_len += unit_len
    if current:
        chunks.append("\n\n".join(current).strip())
    return chunks


def call_deepseek(endpoint: str, api_key: str, model: str, prompt: str, retries: int) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.35,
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
            with urllib.request.urlopen(request, timeout=180) as response:
                body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"].strip() + "\n"
        except urllib.error.HTTPError as exc:
            last_error = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001 - keep resumable batch alive
            last_error = str(exc)
        if attempt < retries:
            time.sleep(8 * attempt)
    raise RuntimeError(last_error)


def recent_context(texts: list[str], max_chars: int = 1400) -> str:
    joined = "\n\n".join(texts[-3:])
    return joined[-max_chars:]


def translate_chapter(
    chapter_path: Path,
    output_dir: Path,
    chunk_dir: Path,
    glossary: str,
    api_key: str,
    endpoint: str,
    model: str,
    max_chars: int,
    retries: int,
    overwrite: bool,
) -> dict[str, Any]:
    chapter_id = chapter_path.stem.replace(".jp", "")
    output = output_dir / f"{chapter_id.replace('chapter_', 'chapter_')}.zh.md"
    chapter_chunks_dir = chunk_dir / chapter_id
    chapter_chunks_dir.mkdir(parents=True, exist_ok=True)
    source = chapter_path.read_text(encoding="utf-8")
    chunks = build_chunks(source, max_chars=max_chars)
    translated_chunks: list[str] = []
    errors: list[dict[str, Any]] = []

    for index, chunk in enumerate(chunks, start=1):
        chunk_input = chapter_chunks_dir / f"chunk_{index:04d}.jp.md"
        chunk_output = chapter_chunks_dir / f"chunk_{index:04d}.zh.md"
        chunk_meta = chapter_chunks_dir / f"chunk_{index:04d}.json"
        chunk_input.write_text(chunk, encoding="utf-8")
        selected_glossary = select_glossary(glossary, chunk)
        fingerprint = make_fingerprint(chunk, selected_glossary, model)
        if chunk_output.exists() and not overwrite:
            translated = chunk_output.read_text(encoding="utf-8")
            cached_meta = read_meta(chunk_meta)
            cached_audit = audit_pair(chunk, translated)
            same_fingerprint = (
                cached_meta.get("fingerprint") == fingerprint and cached_audit["status"] != "fail"
            )
            legacy_valid = not cached_meta.get("fingerprint") and cached_audit["status"] in {"pass", "warn"}
            if same_fingerprint or legacy_valid:
                translated_chunks.append(translated.strip())
                if legacy_valid:
                    cached_meta.update(
                        {
                            "fingerprint": fingerprint,
                            "prompt_version": PROMPT_VERSION,
                            "cache_validation": "legacy_output_passed_audit",
                            "audit": cached_audit,
                        }
                    )
                    chunk_meta.write_text(json.dumps(cached_meta, ensure_ascii=False, indent=2), encoding="utf-8")
                continue
        prompt = f"""# 术语表
{selected_glossary or "(no matching glossary entries)"}

# 上文译文片段
{recent_context(translated_chunks)}

# 当前章节
{chapter_path.name}

# 待翻译日文 OCR
{chunk}
"""
        try:
            translated = ""
            audit: dict[str, Any] = {}
            quality_prompt = prompt
            for quality_attempt in range(1, 3):
                translated = call_deepseek(endpoint, api_key, model, quality_prompt, retries)
                audit = audit_pair(chunk, translated)
                if audit["status"] != "fail":
                    break
                quality_prompt = (
                    prompt
                    + "\n\nThe previous answer failed automatic validation: "
                    + audit["flags"]
                    + ". Translate the complete source again. Output only Chinese Markdown."
                )
            if audit.get("status") == "fail":
                raise RuntimeError(f"translation failed automatic audit: {audit.get('flags')}")
            chunk_output.write_text(translated, encoding="utf-8")
            chunk_meta.write_text(
                json.dumps(
                    {
                        "chapter": chapter_path.name,
                        "chunk_index": index,
                        "source_japanese_chars": japanese_len(chunk),
                        "output_chars": len(translated),
                        "model": model,
                        "prompt_version": PROMPT_VERSION,
                        "fingerprint": fingerprint,
                        "glossary_entries": len(selected_glossary.splitlines()) if selected_glossary else 0,
                        "audit": audit,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            translated_chunks.append(translated.strip())
            print(f"Translated {chapter_path.name} chunk {index}/{len(chunks)}")
        except Exception as exc:  # noqa: BLE001
            error = {"chapter": chapter_path.name, "chunk": index, "error": str(exc)}
            errors.append(error)
            (chapter_chunks_dir / f"chunk_{index:04d}.error.json").write_text(
                json.dumps(error, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"ERROR {chapter_path.name} chunk {index}: {exc}")
            break

    if translated_chunks:
        output_dir.mkdir(parents=True, exist_ok=True)
        output.write_text("\n\n".join(part.strip() for part in translated_chunks).rstrip() + "\n", encoding="utf-8")
    return {
        "chapter": chapter_path.name,
        "chunks": len(chunks),
        "translated_chunks": len(translated_chunks),
        "complete": len(translated_chunks) == len(chunks) and not errors,
        "output": str(output) if output.exists() else "",
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Translate chapter Markdown files with DeepSeek in resumable chunks")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--glossary")
    parser.add_argument("--model", default="deepseek-v4-flash")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    parser.add_argument("--max-japanese-chars", type=int, default=1800)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"Missing API key env var: {args.api_key_env}")
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    chunk_dir = output_dir / "chunks"
    glossary = read_optional(args.glossary)
    chapter_paths = sorted(input_dir.glob("chapter_*.jp.md"))
    if not chapter_paths:
        raise SystemExit(f"No chapter_*.jp.md files found in {input_dir}")

    summary = [
        translate_chapter(
            chapter_path,
            output_dir,
            chunk_dir,
            glossary,
            api_key,
            args.endpoint,
            args.model,
            args.max_japanese_chars,
            args.retries,
            args.overwrite,
        )
        for chapter_path in chapter_paths
    ]
    (output_dir / "translation_summary.json").write_text(
        json.dumps({"chapters": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = ["# Translation Summary", ""]
    for item in summary:
        status = "complete" if item["complete"] else "incomplete"
        lines.append(
            f"- `{item['chapter']}`: {status}, chunks `{item['translated_chunks']}/{item['chunks']}`"
        )
        for error in item["errors"]:
            lines.append(f"  - ERROR chunk `{error['chunk']}`: {error['error']}")
    (output_dir / "translation_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    failed = [item for item in summary if not item["complete"]]
    if failed:
        raise SystemExit(f"Incomplete translations: {len(failed)} chapter(s)")


if __name__ == "__main__":
    main()

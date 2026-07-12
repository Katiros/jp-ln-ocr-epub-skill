#!/usr/bin/env python3
"""Apply manually reviewed page text/type overrides to an OCR output."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from ocr_paddle_book import page_stem, read_manifest, resolve_manifest, write_json, write_quality_report
from sync_ocr_review_state import sync_output


FIELDS = ["page", "kind", "action", "note", "text"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply page overrides after visual OCR review")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overrides", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--confidence-threshold", type=float, default=0.82)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    overrides = json.loads(Path(args.overrides).read_text(encoding="utf-8"))
    manifest_path = resolve_manifest(output_dir, args.manifest)
    manifest = read_manifest(manifest_path)
    pages = {int(page["index"]): page for page in manifest["pages"]}
    rows: list[dict[str, str]] = []

    for item in overrides.get("pages", []):
        index = int(item["page"])
        page = pages.get(index)
        if not page:
            continue
        stem = page_stem(index)
        text_path = output_dir / "03_ordered_jp" / f"{stem}.txt"
        text = item.get("text")
        action = str(item.get("action", "accept"))
        kind = item.get("kind")
        note = str(item.get("note", "visual OCR review"))
        if text is not None:
            text_path.parent.mkdir(parents=True, exist_ok=True)
            text_path.write_text(str(text).rstrip() + "\n", encoding="utf-8")
            page["ordered_jp"] = str(text_path)
            page["char_count"] = len(str(text).replace("\n", ""))
        if kind:
            page["kind"] = str(kind)
        if action in {"accept", "manual_text", "skip"}:
            page["ocr_blocking_review"] = False
            page["ocr_retry_status"] = action
            page["ocr_status"] = "visual_reviewed"
        page["visual_ocr_review"] = True
        page["visual_ocr_note"] = note
        rows.append(
            {
                "page": f"{index:04d}",
                "kind": str(page.get("kind", "")),
                "action": action,
                "note": note,
                "text": "" if text is None else str(text).replace("\n", "\\n"),
            }
        )

    write_json(manifest_path, manifest)
    sync_output(output_dir, manifest_path)
    write_quality_report(output_dir, manifest, args.confidence_threshold)
    csv_path = output_dir / "logs" / "visual_ocr_overrides.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    md_lines = ["# Visual OCR Overrides", ""]
    for row in rows:
        md_lines.append(f"- page `{row['page']}` | `{row['action']}` | `{row['kind']}` | {row['note']}")
    (output_dir / "logs" / "visual_ocr_overrides.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(csv_path)


if __name__ == "__main__":
    main()

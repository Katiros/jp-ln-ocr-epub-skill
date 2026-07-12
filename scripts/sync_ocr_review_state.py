#!/usr/bin/env python3
"""Reconcile OCR retry CSV rows with explicit review state in the manifest."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

from ocr_paddle_book import read_manifest, resolve_manifest


RELEASED = {"accept", "accepted", "manual_text", "skip"}


def sync_report(path: Path, pages: dict[str, dict[str, Any]]) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    changed = 0
    for row in rows:
        page = pages.get(str(row.get("page", "")).zfill(4))
        if not page or page.get("ocr_blocking_review"):
            continue
        action = str(page.get("ocr_retry_status", "")).strip().lower()
        explicitly_reviewed = bool(page.get("visual_ocr_review")) or action in RELEASED
        if not explicitly_reviewed or action not in RELEASED:
            continue
        status = "accepted" if action in {"accept", "accepted"} else action
        note = str(
            page.get("visual_ocr_note")
            or page.get("ocr_retry_review_note")
            or "reconciled from manifest review state"
        )
        updates = {"status": status, "decision": action, "review_note": note}
        if any(str(row.get(key, "")) != value for key, value in updates.items()):
            row.update(updates)
            changed += 1
    if not changed:
        return 0
    for key in ("status", "decision", "review_note"):
        if key not in fieldnames:
            fieldnames.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return changed


def sync_output(output_dir: Path, manifest_path: Path | None = None) -> dict[str, int]:
    resolved_manifest = manifest_path or resolve_manifest(output_dir, None)
    manifest = read_manifest(resolved_manifest)
    pages = {f"{int(page['index']):04d}": page for page in manifest.get("pages", [])}
    results: dict[str, int] = {}
    for relative in ("logs/ocr_retry_report.csv", "08_review/ocr_retry_report.csv"):
        results[relative] = sync_report(output_dir / relative, pages)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync OCR retry reports with manifest review state")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--manifest")
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    manifest_path = Path(args.manifest) if args.manifest else None
    results = sync_output(output_dir, manifest_path)
    for path, changed in results.items():
        print(f"{path}: updated {changed} row(s)")


if __name__ == "__main__":
    main()

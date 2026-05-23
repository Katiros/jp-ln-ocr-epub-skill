#!/usr/bin/env python3
"""Apply human decisions for retried OCR pages to the manifest."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from ocr_paddle_book import read_manifest, resolve_manifest, write_json, write_quality_report

ACCEPT = {"accept", "accepted", "approve", "approved", "ok", "yes", "确认", "通过"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply OCR retry review decisions")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--report")
    parser.add_argument("--confidence-threshold", type=float, default=0.82)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    manifest_path = resolve_manifest(output_dir, args.manifest)
    review_report = output_dir / "08_review" / "ocr_retry_report.csv"
    report_path = Path(args.report) if args.report else (
        review_report if review_report.exists() else output_dir / "logs" / "ocr_retry_report.csv"
    )
    manifest = read_manifest(manifest_path)
    pages = {f"{int(page['index']):04d}": page for page in manifest["pages"]}
    applied = 0
    with report_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            decision = str(row.get("decision", "")).strip().lower()
            if decision not in ACCEPT:
                continue
            page = pages.get(str(row.get("page", "")).zfill(4))
            if not page:
                continue
            page["ocr_retry_status"] = "accepted"
            page["ocr_blocking_review"] = False
            page["ocr_retry_review_note"] = row.get("review_note", "")
            applied += 1
    write_json(manifest_path, manifest)
    write_quality_report(output_dir, manifest, args.confidence_threshold)
    print(f"Applied accepted OCR retry pages: {applied}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Conservative Japanese OCR text correction before translation.

This pass fixes high-confidence OCR omissions such as missing small っ/ー in
known forms, and writes a CSV report for manual review. It does not overwrite
the cleaned OCR source by default.
"""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path


PAGE_RE = re.compile(r"page_(\d+)\.txt$")
SENTENCE_FINAL = re.compile(r"(かった|だった|られた|された|していた|ていた|である|なのだ)$")
PUNCTUATION = set("。.!?！？』」）)")


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    replacement: str
    label: str
    note: str


RULES = [
    Rule(re.compile(r"なかた"), "なかった", "missing_small_tsu", "common past negative OCR omission"),
    Rule(re.compile(r"だた"), "だった", "missing_small_tsu", "common past copula OCR omission"),
    Rule(re.compile(r"じと(?=外界|見|観察|息|待|睨)"), "じっと", "missing_small_tsu", "じっと context"),
    Rule(re.compile(r"(?<=を)乗取"), "乗っ取", "missing_small_tsu", "乗っ取る compound"),
    Rule(re.compile(r"(?<=を)覆(?=そう|す|せ|した|して|し)"), "覆っ", "missing_small_tsu", "覆う inflection"),
    Rule(re.compile(r"アレイスタ(?!ー)"), "アレイスター", "long_vowel", "established name"),
    Rule(re.compile(r"クロウリ(?!ー)"), "クロウリー", "long_vowel", "established name"),
    Rule(re.compile(r"キングスフド"), "キングスフォード", "known_name", "established name"),
    Rule(re.compile(r"アナザバイブル"), "アナザーバイブル", "long_vowel", "established term"),
    Rule(re.compile(r"シプレンゲル"), "シュプレンゲル", "known_name", "established name"),
    Rule(re.compile(r"オカルテクス"), "オカルティクス", "known_term", "R&C Occultics"),
]


SUSPICIOUS = [
    (re.compile(r"[ぁ-ゖ]た($|[、。！？])"), "possible_missing_small_tsu"),
    (re.compile(r"[ァ-ヴ]{3,}(?<!ー)(?=[はがをにへとで、。！？]|$)"), "possible_missing_long_vowel"),
    (re.compile(r"^[^#<].*[^。.!?！？』」）)]$"), "possible_missing_sentence_punctuation"),
]


def should_add_period(original: str, corrected: str) -> bool:
    stripped = corrected.strip()
    if not stripped or stripped[-1] in PUNCTUATION:
        return False
    if stripped.startswith("#") or stripped.startswith("<!--"):
        return False
    if len(stripped) > 40:
        return False
    return bool(SENTENCE_FINAL.search(stripped))


def correct_line(line: str, source_name: str, line_no: int) -> tuple[str, list[dict[str, str]]]:
    corrected = line
    records: list[dict[str, str]] = []
    for rule in RULES:
        next_text, count = rule.pattern.subn(rule.replacement, corrected)
        if count:
            records.append(
                {
                    "file": source_name,
                    "line": str(line_no),
                    "type": rule.label,
                    "before": corrected,
                    "after": next_text,
                    "note": rule.note,
                }
            )
            corrected = next_text
    if should_add_period(line, corrected):
        before = corrected
        corrected += "。"
        records.append(
            {
                "file": source_name,
                "line": str(line_no),
                "type": "added_sentence_period",
                "before": before,
                "after": corrected,
                "note": "short line ending in finite form",
            }
        )
    for pattern, label in SUSPICIOUS:
        if pattern.search(corrected):
            records.append(
                {
                    "file": source_name,
                    "line": str(line_no),
                    "type": f"review_{label}",
                    "before": line,
                    "after": corrected,
                    "note": "review only; not necessarily changed",
                }
            )
    return corrected, records


def correct_file(input_path: Path, output_path: Path) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    output_lines: list[str] = []
    for line_no, line in enumerate(input_path.read_text(encoding="utf-8").splitlines(), start=1):
        corrected, line_records = correct_line(line, input_path.name, line_no)
        output_lines.append(corrected)
        records.extend(line_records)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(output_lines).rstrip() + "\n", encoding="utf-8")
    return records


def input_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted([item for item in path.glob("*.txt") if PAGE_RE.match(item.name)] + list(path.glob("*.jp.md")))


def write_report(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["file", "line", "type", "before", "after", "note"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in fields} for row in rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply conservative Japanese OCR correction")
    parser.add_argument("--input", required=True, help="Input file or directory, usually 04_cleaned_jp")
    parser.add_argument("--output-dir", required=True, help="Output directory, usually 04_corrected_jp")
    parser.add_argument("--report", required=True, help="CSV report path")
    parser.add_argument("--applied-report", help="CSV report containing only applied corrections")
    parser.add_argument("--review-report", help="CSV report containing only review-only warnings")
    args = parser.parse_args()

    source = Path(args.input)
    output_dir = Path(args.output_dir)
    all_records: list[dict[str, str]] = []
    for input_path in input_files(source):
        all_records.extend(correct_file(input_path, output_dir / input_path.name))
    write_report(Path(args.report), all_records)
    applied = [row for row in all_records if not row.get("type", "").startswith("review_")]
    review = [row for row in all_records if row.get("type", "").startswith("review_")]
    report_path = Path(args.report)
    applied_path = Path(args.applied_report) if args.applied_report else report_path.with_name("ocr_corrections_applied.csv")
    review_path = Path(args.review_report) if args.review_report else report_path.with_name("ocr_corrections_review.csv")
    write_report(applied_path, applied)
    write_report(review_path, review)
    print(f"Wrote corrected OCR text: {output_dir}")
    print(f"Wrote correction report: {args.report}")
    print(f"Wrote applied corrections: {applied_path}")
    print(f"Wrote review warnings: {review_path}")
    print(f"Report rows: {len(all_records)}")
    print(f"Applied rows: {len(applied)}")
    print(f"Review rows: {len(review)}")


if __name__ == "__main__":
    main()

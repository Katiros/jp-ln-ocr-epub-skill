#!/usr/bin/env python3
"""Retry OCR pages whose first pass likely omitted substantial body text.

The first OCR pass is retained for traceability. This stage creates enhanced
image variants for low-confidence or local text-count outlier pages, reruns
PaddleOCR, selects the most complete plausible result, and records pages that
must be manually checked before translation.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from ocr_paddle_book import (
    SKIP_KINDS_DEFAULT,
    box_area,
    classify_after_ocr,
    clean_ordered_text,
    compact_raw_result,
    extract_lines,
    image_area,
    load_yaml,
    make_ocr,
    order_vertical_rl,
    page_stem,
    read_manifest,
    resolve_manifest,
    run_page,
    split_ruby_candidates,
    write_grouped_ruby_csv,
    write_json,
    write_ruby_page_report,
    write_ruby_csv,
    write_quality_report,
)


def mean_confidence(lines: list[Any]) -> float | None:
    scores = [line.score for line in lines if line.score is not None and not math.isnan(line.score)]
    return round(sum(scores) / len(scores), 4) if scores else None

JP_RANGES = (
    (0x3040, 0x30FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
)
SAFE_PUNCTUATION = set(
    "\u3001\u3002\u300c\u300d\u300e\u300f\u3010\u3011\uff08\uff09"
    "\u2026\u2014\u30fb\u3005\u3006\u3007\uff01\uff1f\uff1a\uff1b"
    "\uff1d\uff0f\uff0d\uff5e<>/|[]{}()'\".,!?;:+-=_%&#@*"
)


def is_japanese_char(char: str) -> bool:
    code = ord(char)
    return char in {"\u3005", "\u3006", "\u3007"} or any(
        start <= code <= end for start, end in JP_RANGES
    )


def text_plausibility(text: str) -> float:
    compact = [char for char in text if not char.isspace()]
    if not compact:
        return 0.0
    japanese = sum(is_japanese_char(char) for char in compact)
    unsafe = sum(
        not (is_japanese_char(char) or char.isalnum() or char in SAFE_PUNCTUATION)
        for char in compact
    )
    replacement = sum(char in {"\ufffd", "?"} for char in compact)
    lines = [line.strip() for line in text.splitlines() if len(line.strip()) >= 3]
    duplicate_fraction = 0.0
    if lines:
        duplicate_fraction = (len(lines) - len(set(lines))) / len(lines)
    japanese_ratio = japanese / len(compact)
    penalty = min(0.35, (unsafe / len(compact)) * 1.8)
    penalty += min(0.25, max(0.0, 0.55 - japanese_ratio) * 0.7)
    penalty += min(0.25, duplicate_fraction * 0.6)
    penalty += min(0.15, replacement * 0.03)
    return round(max(0.35, 1.0 - penalty), 4)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def local_reference_chars(pages: list[dict[str, Any]], position: int, radius: int = 3) -> int | None:
    values: list[int] = []
    start = max(0, position - radius)
    end = min(len(pages), position + radius + 1)
    for i in range(start, end):
        if i == position:
            continue
        other = pages[i]
        if other.get("kind") != "body":
            continue
        count = other.get("char_count")
        if isinstance(count, int) and count > 0:
            values.append(count)
    return round(statistics.median(values)) if values else None


def page_retry_reasons(
    pages: list[dict[str, Any]],
    position: int,
    confidence_threshold: float,
    text_ratio_threshold: float,
    min_reference_chars: int,
) -> tuple[list[str], int | None]:
    page = pages[position]
    if str(page.get("kind", "")) in SKIP_KINDS_DEFAULT:
        return [], None
    if str(page.get("ocr_status", "")) not in {"done", "cached", "reocr_recovered", "reocr_unresolved"}:
        return [], None
    reasons: list[str] = []
    conf = page.get("mean_confidence")
    if isinstance(conf, (int, float)) and conf < confidence_threshold:
        reasons.append(f"confidence<{confidence_threshold:.2f}")
    reference = local_reference_chars(pages, position)
    chars = page.get("char_count")
    if (
        page.get("kind") == "body"
        and isinstance(reference, int)
        and reference >= min_reference_chars
        and isinstance(chars, int)
        and chars < reference * text_ratio_threshold
    ):
        reasons.append(f"char_count<{text_ratio_threshold:.2f}*nearby_median({reference})")
    return reasons, reference


def save_retry_variants(image_path: Path, target_dir: Path) -> list[tuple[str, Path]]:
    target_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as source:
        rgb = source.convert("RGB")
        enlarged = rgb.resize((rgb.width * 2, rgb.height * 2), Image.Resampling.LANCZOS)
        enhanced = ImageEnhance.Contrast(enlarged).enhance(1.45).filter(
            ImageFilter.UnsharpMask(radius=1.5, percent=165, threshold=2)
        )
        enhanced_path = target_dir / "upscale_contrast.png"
        enhanced.save(enhanced_path)

        gray = ImageOps.grayscale(enlarged)
        gray = ImageEnhance.Contrast(gray).enhance(1.7).filter(
            ImageFilter.UnsharpMask(radius=1.3, percent=180, threshold=2)
        )
        gray_path = target_dir / "grayscale_sharpen.png"
        gray.save(gray_path)

        threshold = gray.point(lambda pixel: 255 if pixel > 188 else 0)
        threshold_path = target_dir / "binarized.png"
        threshold.save(threshold_path)
    return [
        ("original_image", image_path),
        ("upscale_contrast", enhanced_path),
        ("grayscale_sharpen", gray_path),
        ("binarized", threshold_path),
    ]


def evaluate_result(
    raw: Any,
    page: dict[str, Any],
    strip_ruby: bool,
    ruby_width_ratio: float,
) -> dict[str, Any]:
    lines = extract_lines(raw)
    text_lines = lines
    ruby_rows: list[dict[str, Any]] = []
    if strip_ruby:
        text_lines, ruby_rows = split_ruby_candidates(lines, ruby_width_ratio)
    ordered = order_vertical_rl(text_lines)
    text = clean_ordered_text(ordered)
    chars = sum(len(line.text.strip()) for line in text_lines)
    conf = mean_confidence(lines)
    area = image_area(page)
    density = round(sum(box_area(line.points) for line in text_lines) / area, 6) if area else None
    kind, reason = classify_after_ocr(page, text_lines, density)
    reliability = 0.5 + 0.5 * (conf if conf is not None else 0.0)
    plausibility = text_plausibility(text)
    return {
        "lines": lines,
        "text_lines": text_lines,
        "ruby_rows": ruby_rows,
        "text": text,
        "char_count": chars,
        "box_count": len(text_lines),
        "raw_box_count": len(lines),
        "mean_confidence": conf,
        "text_density": density,
        "kind": kind,
        "reason": reason,
        "text_plausibility": plausibility,
        "score": round(chars * reliability * plausibility, 3),
    }


def is_better(candidate: dict[str, Any], best: dict[str, Any]) -> bool:
    candidate_chars = int(candidate["char_count"])
    best_chars = int(best["char_count"])
    candidate_score = float(candidate["score"])
    best_score = float(best["score"])
    meaningful_gain = max(10, round(best_chars * 0.06))
    candidate_conf = candidate["mean_confidence"] if candidate["mean_confidence"] is not None else 0.0
    best_conf = best["mean_confidence"] if best["mean_confidence"] is not None else 0.0
    candidate_plausibility = float(candidate.get("text_plausibility", 1.0))
    best_plausibility = float(best.get("text_plausibility", 1.0))
    if (
        candidate_plausibility < best_plausibility - 0.12
        and candidate_chars < best_chars + max(50, round(best_chars * 0.50))
    ):
        return False
    if candidate_conf < best_conf - 0.15 and candidate_chars < best_chars + max(30, round(best_chars * 0.50)):
        return False
    if candidate_chars >= best_chars + meaningful_gain and candidate_score >= best_score * 0.88:
        return True
    return candidate_score > best_score * 1.05 and candidate_chars >= best_chars * 0.95


def write_report(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "page",
        "file",
        "reasons",
        "reference_chars",
        "baseline_confidence",
        "baseline_chars",
        "chosen_variant",
        "final_confidence",
        "final_chars",
        "char_gain",
        "status",
        "decision",
        "review_note",
        "attempts",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_report_md(path: Path, rows: list[dict[str, Any]]) -> None:
    unresolved = [row for row in rows if row["status"] == "blocking_review"]
    length_review = [row for row in rows if row["status"] == "length_review"]
    lines = [
        "# OCR 自动重识别报告",
        "",
        "低置信度页或正文长度明显异常的页面已经自动使用增强图像重跑 OCR。",
        "首次低置信度页即使重跑后指标提高，也必须人工抽看正文；在确认前仍为 `blocking_review`，不应进入翻译。",
        "",
        f"- 自动重识别页面数：`{len(rows)}`",
        f"- 等待人工确认、仍阻断翻译的页面数：`{len(unresolved)}`",
        f"- 字数异常但不硬阻断、建议看原图的页面数：`{len(length_review)}`",
        "",
        "## 页面结果",
        "",
    ]
    if not rows:
        lines.append("- 没有触发自动重识别的页面。")
    for row in rows:
        lines.append(
            f"- page `{row['page']}` | `{row['status']}` | "
            f"chars `{row['baseline_chars']}` -> `{row['final_chars']}` | "
            f"conf `{row['baseline_confidence']}` -> `{row['final_confidence']}` | "
            f"variant=`{row['chosen_variant']}` | `{row['file']}`"
        )
        lines.append(f"  - 触发原因：{row['reasons']}")
    lines.extend(
        [
            "",
            "## 如何解除阻断",
            "",
            "1. 打开 `08_review/ocr_retry_report.csv`（或日志目录中的同名文件），对照原图检查 `blocking_review` 页面在 `03_ordered_jp/` 中的正文。",
            "2. 如果正文已经完整可用，在该行 `decision` 填 `accept`；仍缺字则保持为空并重新 OCR 或手工修正文稿。",
            "3. 运行 `apply_ocr_retry_review.py --output-dir <输出目录>` 回写确认结果。",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Retry low-confidence or suspiciously short OCR pages")
    parser.add_argument("--config")
    parser.add_argument("--manifest")
    parser.add_argument("--output-dir")
    parser.add_argument("--confidence-threshold", type=float)
    parser.add_argument("--text-ratio-threshold", type=float)
    parser.add_argument("--min-reference-chars", type=int)
    parser.add_argument("--start-page", type=int)
    parser.add_argument("--end-page", type=int)
    args = parser.parse_args()

    config = load_yaml(Path(args.config)) if args.config else {}
    output_value = args.output_dir or config.get("output", {}).get("dir", "")
    if not output_value:
        raise SystemExit("Output directory is required")
    output_dir = Path(output_value).expanduser()
    manifest_path = resolve_manifest(output_dir, args.manifest)
    manifest = read_manifest(manifest_path)
    ocr_cfg = config.get("ocr", {})
    retry_cfg = ocr_cfg.get("retry", {})
    layout_cfg = config.get("layout", {})
    threshold = float(args.confidence_threshold or ocr_cfg.get("confidence_threshold", 0.82))
    ratio = float(args.text_ratio_threshold or retry_cfg.get("text_ratio_threshold", 0.65))
    min_reference = int(args.min_reference_chars or retry_cfg.get("min_reference_chars", 260))
    device = ocr_cfg.get("device", "gpu")
    lang = ocr_cfg.get("lang", "japan")
    use_orientation = bool(ocr_cfg.get("detect_orientation", True))
    strip_ruby = bool(layout_cfg.get("strip_ruby_candidates", True))
    ruby_width_ratio = float(layout_cfg.get("ruby_width_ratio", 0.72))

    pages = manifest["pages"]
    retry_items: list[tuple[dict[str, Any], list[str], int | None]] = []
    for position, page in enumerate(pages):
        index = int(page["index"])
        if args.start_page is not None and index < args.start_page:
            continue
        if args.end_page is not None and index > args.end_page:
            continue
        reasons, reference = page_retry_reasons(pages, position, threshold, ratio, min_reference)
        if reasons:
            retry_items.append((page, reasons, reference))

    raw_dir = output_dir / "02_ocr_raw"
    ordered_dir = output_dir / "03_ordered_jp"
    retry_image_dir = output_dir / "01_preprocessed" / "ocr_retry"
    retry_raw_dir = raw_dir / "retry"
    ruby_page_dir = raw_dir / "ruby_candidates"
    ruby_rows_existing = read_csv(output_dir / "logs" / "ruby_candidates.csv")
    pages_replaced = {f"{int(page['index']):04d}" for page, _, _ in retry_items}
    ruby_rows = [row for row in ruby_rows_existing if row.get("page") not in pages_replaced]
    report_path = output_dir / "logs" / "ocr_retry_report.csv"
    prior_report_rows = {row.get("page", ""): row for row in read_csv(report_path)}
    report_rows: list[dict[str, Any]] = []

    if retry_items:
        ocr = make_ocr(device=device, lang=lang, use_orientation=use_orientation)
    else:
        ocr = None

    for page, reasons, reference in retry_items:
        index = int(page["index"])
        stem = page_stem(index)
        canonical_raw = raw_dir / f"{stem}.json"
        baseline_raw = json.loads(canonical_raw.read_text(encoding="utf-8"))
        baseline = evaluate_result(baseline_raw, page, strip_ruby, ruby_width_ratio)
        best = baseline
        chosen_variant = "original"
        attempts = [
            {
                "variant": "original",
                "confidence": baseline["mean_confidence"],
                "chars": baseline["char_count"],
                "score": baseline["score"],
                "plausibility": baseline["text_plausibility"],
            }
        ]
        variants = save_retry_variants(Path(page["abs_path"]), retry_image_dir / stem)
        for variant, image_path in variants:
            raw = run_page(ocr, image_path)
            result = evaluate_result(raw, page, strip_ruby, ruby_width_ratio)
            write_json(retry_raw_dir / stem / f"{variant}.json", compact_raw_result(result["lines"]))
            attempts.append(
                {
                    "variant": variant,
                    "confidence": result["mean_confidence"],
                    "chars": result["char_count"],
                    "score": result["score"],
                    "plausibility": result["text_plausibility"],
                }
            )
            if is_better(result, best):
                best = result
                chosen_variant = variant

        remaining_reasons: list[str] = []
        had_low_confidence = any(reason.startswith("confidence<") for reason in reasons)
        final_conf = best["mean_confidence"]
        if isinstance(final_conf, (int, float)) and final_conf < threshold:
            remaining_reasons.append(f"confidence<{threshold:.2f}")
        if (
            page.get("kind") == "body"
            and isinstance(reference, int)
            and reference >= min_reference
            and int(best["char_count"]) < reference * ratio
        ):
            remaining_reasons.append(f"char_count<{ratio:.2f}*nearby_median({reference})")
        still_short = any(reason.startswith("char_count<") for reason in remaining_reasons)
        prior_row = prior_report_rows.get(f"{index:04d}", {})
        prior_decision = str(prior_row.get("decision", "")).strip().lower()
        accepted = prior_decision in {"accept", "accepted", "approve", "approved", "ok", "yes", "确认", "通过"}
        if had_low_confidence and accepted:
            status = "accepted"
        elif had_low_confidence:
            status = "blocking_review"
        elif still_short:
            status = "length_review"
        else:
            status = "recovered"

        write_json(canonical_raw, compact_raw_result(best["lines"]))
        (ordered_dir / f"{stem}.txt").write_text(best["text"], encoding="utf-8")
        for row in best["ruby_rows"]:
            row["page"] = f"{index:04d}"
            row["file"] = page.get("file", "")
            ruby_rows.append(row)
        ruby_page_path = ruby_page_dir / f"{stem}.json"
        if best["ruby_rows"]:
            write_ruby_page_report(ruby_page_path, page, best["ruby_rows"])
        elif ruby_page_path.exists():
            ruby_page_path.unlink()
        page.update(
            {
                "kind": best["kind"],
                "reason": best["reason"],
                "ocr_status": "reocr_unresolved" if status == "blocking_review" else "reocr_recovered",
                "box_count": best["box_count"],
                "raw_box_count": best["raw_box_count"],
                "ruby_candidate_count": len(best["ruby_rows"]),
                "char_count": best["char_count"],
                "mean_confidence": best["mean_confidence"],
                "text_density": best["text_density"],
                "ocr_retry_status": status,
                "ocr_retry_variant": chosen_variant,
                "ocr_retry_reasons": reasons,
                "ocr_retry_blocking_reasons": remaining_reasons,
                "ocr_blocking_review": status == "blocking_review",
            }
        )
        report_rows.append(
            {
                "page": f"{index:04d}",
                "file": page.get("file", ""),
                "reasons": "; ".join(reasons),
                "reference_chars": reference if reference is not None else "",
                "baseline_confidence": baseline["mean_confidence"],
                "baseline_chars": baseline["char_count"],
                "chosen_variant": chosen_variant,
                "final_confidence": best["mean_confidence"],
                "final_chars": best["char_count"],
                "char_gain": int(best["char_count"]) - int(baseline["char_count"]),
                "status": status,
                "decision": prior_row.get("decision", ""),
                "review_note": prior_row.get("review_note", ""),
                "attempts": json.dumps(attempts, ensure_ascii=False),
            }
        )
        print(
            f"Retry OCR page {index:04d}: {chosen_variant}, "
            f"chars={baseline['char_count']}->{best['char_count']}, "
            f"conf={baseline['mean_confidence']}->{best['mean_confidence']}, {status}"
        )

    for row in report_rows:
        prior_report_rows[row["page"]] = row
    report_rows = sorted(prior_report_rows.values(), key=lambda row: row.get("page", ""))
    pages_by_index = {f"{int(page['index']):04d}": page for page in manifest["pages"]}
    for row in report_rows:
        if "confidence<" not in str(row.get("reasons", "")):
            continue
        page = pages_by_index.get(str(row.get("page", "")).zfill(4))
        if not page:
            continue
        decision = str(row.get("decision", "")).strip().lower()
        accepted = decision in {"accept", "accepted", "approve", "approved", "ok", "yes", "确认", "通过"}
        if accepted:
            row["status"] = "accepted"
            page["ocr_retry_status"] = "accepted"
            page["ocr_blocking_review"] = False
            continue
        row["status"] = "blocking_review"
        page["ocr_retry_status"] = "blocking_review"
        page["ocr_blocking_review"] = True
        reasons = list(page.get("ocr_retry_blocking_reasons", []))
        marker = "initial_low_confidence_requires_confirmation"
        if marker not in reasons:
            reasons.append(marker)
        page["ocr_retry_blocking_reasons"] = reasons
    write_json(manifest_path, manifest)
    write_ruby_csv(output_dir / "logs" / "ruby_candidates.csv", ruby_rows)
    write_grouped_ruby_csv(output_dir / "logs" / "ruby_candidates_grouped.csv", ruby_rows)
    write_report(report_path, report_rows)
    write_report_md(output_dir / "logs" / "ocr_retry_report.md", report_rows)
    write_quality_report(output_dir, manifest, threshold)
    print(output_dir / "logs" / "ocr_retry_report.md")


if __name__ == "__main__":
    main()

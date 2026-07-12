#!/usr/bin/env python3
"""Generate Chinese static HTML review reports from pipeline artifacts."""

from __future__ import annotations

import argparse
import csv
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def badge(status: str) -> str:
    key = status.lower().strip() or "unknown"
    css = {
        "pass": "ok",
        "ok": "ok",
        "accepted": "ok",
        "accept": "ok",
        "recovered": "ok",
        "manual_text": "info",
        "skip": "muted",
        "warn": "warn",
        "length_review": "warn",
        "review": "review",
        "blocking_review": "bad",
        "fail": "bad",
        "missing": "bad",
    }.get(key, "muted")
    return f'<span class="badge {css}">{esc(status or "unknown")}</span>'


CSS = """
:root {
  color-scheme: light;
  --bg: #f4f6f5;
  --panel: #ffffff;
  --text: #202522;
  --muted: #66706a;
  --line: #d9dfdb;
  --green: #1f7a4c;
  --green-bg: #e9f6ef;
  --amber: #8a5b08;
  --amber-bg: #fff4d9;
  --red: #a22a2a;
  --red-bg: #fdeaea;
  --teal: #176d75;
  --teal-bg: #e6f5f6;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: "Microsoft YaHei", "Noto Sans CJK SC", Arial, sans-serif;
  font-size: 14px;
  line-height: 1.55;
}
header {
  background: #242b27;
  color: #fff;
  padding: 22px 28px;
}
header h1 { margin: 0; font-size: 24px; letter-spacing: 0; }
header p { margin: 5px 0 0; color: #cbd3ce; }
nav {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 28px;
  background: #fff;
  border-bottom: 1px solid var(--line);
}
nav a {
  color: #30473a;
  text-decoration: none;
  padding: 5px 9px;
  border: 1px solid var(--line);
  border-radius: 4px;
}
main { max-width: 1280px; margin: 0 auto; padding: 22px 28px 48px; }
h2 { margin: 26px 0 10px; font-size: 18px; letter-spacing: 0; }
.summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 10px;
}
.metric {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 13px 14px;
}
.metric strong { display: block; font-size: 24px; }
.metric span { color: var(--muted); }
.gate {
  margin-top: 14px;
  padding: 12px 14px;
  border-left: 4px solid var(--green);
  background: var(--green-bg);
}
.gate.bad { border-color: var(--red); background: var(--red-bg); }
.panel {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
}
.panel .body { padding: 14px; }
.table-wrap { overflow: auto; }
table { width: 100%; border-collapse: collapse; min-width: 760px; }
th, td {
  padding: 8px 10px;
  text-align: left;
  vertical-align: top;
  border-bottom: 1px solid var(--line);
}
th {
  position: sticky;
  top: 0;
  background: #eef1ef;
  color: #39413c;
  font-weight: 600;
}
tr:hover td { background: #fafcfb; }
.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 12px;
  white-space: nowrap;
}
.badge.ok { color: var(--green); background: var(--green-bg); }
.badge.warn, .badge.review { color: var(--amber); background: var(--amber-bg); }
.badge.bad { color: var(--red); background: var(--red-bg); }
.badge.info { color: var(--teal); background: var(--teal-bg); }
.badge.muted { color: #59615c; background: #ecefed; }
.links { display: flex; flex-wrap: wrap; gap: 8px; }
.links a { color: #176d75; }
.note { color: var(--muted); }
details { border-top: 1px solid var(--line); }
details summary { cursor: pointer; padding: 11px 14px; font-weight: 600; }
code { background: #edf0ee; padding: 1px 4px; border-radius: 3px; }
@media (max-width: 700px) {
  header, nav, main { padding-left: 14px; padding-right: 14px; }
  header h1 { font-size: 20px; }
}
"""


def nav() -> str:
    return """<nav>
<a href="index.html">复核首页</a>
<a href="ocr_retry_report.html">OCR 重识别</a>
<a href="translation_chunk_audit.html">翻译审计</a>
<a href="agent_self_review.html">Agent 自检</a>
<a href="README_REVIEW.md">Markdown 说明</a>
</nav>"""


def page(title: str, subtitle: str, content: str) -> str:
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<header><h1>{esc(title)}</h1><p>{esc(subtitle)} · 生成于 {generated}</p></header>
{nav()}
<main>{content}</main>
</body>
</html>
"""


def metric(label: str, value: Any) -> str:
    return f'<div class="metric"><strong>{esc(value)}</strong><span>{esc(label)}</span></div>'


def table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{esc(item)}</th>" for item in headers)
    body = "".join("<tr>" + "".join(f"<td>{item}</td>" for item in row) + "</tr>" for row in rows)
    if not rows:
        body = f'<tr><td colspan="{len(headers)}" class="note">无记录</td></tr>'
    return f'<div class="panel table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def write_ocr_report(review_dir: Path, rows: list[dict[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    body_rows: list[list[str]] = []
    for row in rows:
        status = row.get("status", "")
        counts[status] = counts.get(status, 0) + 1
        body_rows.append(
            [
                esc(row.get("page")),
                badge(status),
                esc(row.get("baseline_confidence")),
                esc(row.get("final_confidence")),
                f"{esc(row.get('baseline_chars'))} → {esc(row.get('final_chars'))}",
                esc(row.get("chosen_variant")),
                esc(row.get("decision")),
                esc(row.get("review_note")),
                esc(row.get("file")),
            ]
        )
    blockers = counts.get("blocking_review", 0)
    content = (
        '<section class="summary">'
        + metric("总记录", len(rows))
        + metric("阻断页", blockers)
        + metric("长度提醒", counts.get("length_review", 0))
        + metric("已接受", counts.get("accepted", 0))
        + metric("人工文本", counts.get("manual_text", 0))
        + "</section>"
        + (
            '<div class="gate">OCR 重识别报告中没有阻断页。</div>'
            if not blockers
            else f'<div class="gate bad">仍有 {blockers} 页阻断翻译。</div>'
        )
        + "<h2>逐页明细</h2>"
        + table(
            ["页", "状态", "初始置信度", "最终置信度", "字数", "方案", "决定", "复核说明", "文件"],
            body_rows,
        )
    )
    (review_dir / "ocr_retry_report.html").write_text(
        page("OCR 重识别报告", "低置信度、短页与视觉复核状态", content),
        encoding="utf-8",
    )
    return counts


def write_translation_report(review_dir: Path, rows: list[dict[str, str]]) -> dict[str, int]:
    counts = {key: 0 for key in ("pass", "warn", "review", "fail")}
    body_rows: list[list[str]] = []
    for row in rows:
        status = row.get("status", "")
        counts[status] = counts.get(status, 0) + 1
        body_rows.append(
            [
                esc(row.get("chapter")),
                esc(row.get("chunk")),
                badge(status),
                esc(row.get("flags")),
                esc(row.get("length_ratio")),
                esc(row.get("kana_count")),
                esc(row.get("copied_source_lines")),
                f"{esc(row.get('source_page_markers'))} / {esc(row.get('translation_page_markers'))}",
            ]
        )
    blocked = counts.get("review", 0) + counts.get("fail", 0)
    content = (
        '<section class="summary">'
        + metric("Chunk 总数", len(rows))
        + metric("通过", counts.get("pass", 0))
        + metric("追溯警告", counts.get("warn", 0))
        + metric("需复核", counts.get("review", 0))
        + metric("硬错误", counts.get("fail", 0))
        + "</section>"
        + (
            '<div class="gate">未发现阻断排版的翻译问题。</div>'
            if not blocked
            else f'<div class="gate bad">仍有 {blocked} 个 chunk 阻断排版。</div>'
        )
        + "<h2>逐 Chunk 明细</h2>"
        + table(
            ["章节", "Chunk", "状态", "标记", "长度比", "假名数", "复制原文行", "页码注释 原/译"],
            body_rows,
        )
    )
    (review_dir / "translation_chunk_audit.html").write_text(
        page("翻译 Chunk 自动审计", "漏译、日文残留、异常长度与模型套话检查", content),
        encoding="utf-8",
    )
    return counts


def write_self_review(
    review_dir: Path,
    manifest: dict[str, Any],
    self_review: dict[str, Any],
    translation_counts: dict[str, int],
) -> None:
    pages = manifest.get("pages", [])
    blockers = [item for item in pages if item.get("ocr_blocking_review")]
    chapters = self_review.get("chapters", [])
    chapter_rows: list[list[str]] = []
    for item in chapters:
        jp = item.get("jp", {})
        zh = item.get("zh", {})
        status = "OK" if zh.get("exists") and zh.get("chars", 0) else "MISSING"
        chapter_rows.append(
            [
                esc(item.get("chapter")),
                badge(status),
                esc(jp.get("chars")),
                esc(zh.get("chars")),
                esc(zh.get("kana_count")),
                esc(zh.get("ocr_note_count")),
            ]
        )
    blocked_translation = translation_counts.get("review", 0) + translation_counts.get("fail", 0)
    content = (
        '<section class="summary">'
        + metric("页面", len(pages))
        + metric("OCR 阻断", len(blockers))
        + metric("日文章节", len(chapters))
        + metric("中文章节", sum(bool(item.get("zh", {}).get("exists")) for item in chapters))
        + metric("翻译阻断", blocked_translation)
        + "</section>"
        + (
            '<div class="gate">OCR、章节文件与翻译审计均未发现阻断项。</div>'
            if not blockers and not blocked_translation
            else '<div class="gate bad">仍有阻断项，请先处理后再制作 EPUB。</div>'
        )
        + "<h2>章节完整性</h2>"
        + table(["章节", "状态", "日文字数", "中文字数", "译文假名", "OCR 疑问"], chapter_rows)
    )
    (review_dir / "agent_self_review.html").write_text(
        page("Agent 总自检", "整本 OCR、章节与翻译完整性", content),
        encoding="utf-8",
    )


def write_index(
    output_dir: Path,
    review_dir: Path,
    manifest: dict[str, Any],
    ocr_counts: dict[str, int],
    translation_counts: dict[str, int],
) -> None:
    pages = manifest.get("pages", [])
    blockers = sum(bool(item.get("ocr_blocking_review")) for item in pages)
    translation_blocked = translation_counts.get("review", 0) + translation_counts.get("fail", 0)
    docx = sorted((output_dir / "chapters").glob("*.docx"))
    gate_ok = blockers == 0 and translation_blocked == 0
    doc_links = "".join(
        f'<a href="../chapters/{esc(item.name)}">{esc(item.name)}</a>' for item in docx
    ) or '<span class="note">尚未生成 Word</span>'
    content = (
        '<section class="summary">'
        + metric("页面总数", len(pages))
        + metric("OCR 阻断", blockers)
        + metric("OCR 长度提醒", ocr_counts.get("length_review", 0))
        + metric("翻译通过", translation_counts.get("pass", 0))
        + metric("翻译警告", translation_counts.get("warn", 0))
        + metric("翻译阻断", translation_blocked)
        + metric("Word 文件", len(docx))
        + "</section>"
        + (
            '<div class="gate"><strong>自动门槛通过。</strong> 当前没有 OCR 或翻译硬阻断项，可进入人工抽查；EPUB 仍建议等人工确认后制作。</div>'
            if gate_ok
            else '<div class="gate bad"><strong>自动门槛未通过。</strong> 请先处理阻断项。</div>'
        )
        + """<h2>重点报告</h2>
<div class="panel"><div class="body links">
<a href="ocr_retry_report.html">查看 OCR 重识别明细</a>
<a href="translation_chunk_audit.html">查看翻译 Chunk 审计</a>
<a href="agent_self_review.html">查看 Agent 总自检</a>
<a href="low_confidence_pages.md">低置信度页 Markdown</a>
<a href="chapter_boundaries_review.md">章节边界</a>
<a href="glossary_review.md">术语复核说明</a>
</div></div>
<h2>Word 审阅文件</h2>"""
        + f'<div class="panel"><div class="body links">{doc_links}</div></div>'
        + """<h2>数据文件</h2>
<div class="panel"><div class="body links">
<a href="ocr_retry_report.csv">OCR CSV</a>
<a href="translation_chunk_audit.csv">翻译审计 CSV</a>
<a href="agent_self_review.json">Agent 自检 JSON</a>
<a href="../00_manifest/manifest.json">Manifest</a>
<a href="../README_OUTPUTS.md">输出目录说明</a>
<a href="../RELEASE_CONTENTS.html">Release 结果清单</a>
</div></div>"""
    )
    (review_dir / "index.html").write_text(
        page("轻小说 OCR 与翻译复核中心", output_dir.name, content),
        encoding="utf-8",
    )


def generate(output_dir: Path) -> list[Path]:
    review_dir = output_dir / "08_review"
    review_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(output_dir / "00_manifest" / "manifest.json")
    self_review = read_json(review_dir / "agent_self_review.json")
    ocr_rows = read_csv(review_dir / "ocr_retry_report.csv")
    translation_rows = read_csv(review_dir / "translation_chunk_audit.csv")
    ocr_counts = write_ocr_report(review_dir, ocr_rows)
    translation_counts = write_translation_report(review_dir, translation_rows)
    write_self_review(review_dir, manifest, self_review, translation_counts)
    write_index(output_dir, review_dir, manifest, ocr_counts, translation_counts)
    return [
        review_dir / "index.html",
        review_dir / "ocr_retry_report.html",
        review_dir / "translation_chunk_audit.html",
        review_dir / "agent_self_review.html",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HTML review reports")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    for path in generate(Path(args.output_dir)):
        print(path)


if __name__ == "__main__":
    main()

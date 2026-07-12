#!/usr/bin/env python3
"""Generate a Chinese HTML and JSON inventory of current release artifacts."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from write_review_html import CSS, esc, metric, table


STAGE_DESCRIPTIONS = {
    "00_manifest": ("页序与章节边界", "manifest、章节范围和断点状态。"),
    "01_preprocessed": ("OCR 预处理", "低质量页增强图像及重识别中间结果。"),
    "02_ocr_raw": ("原始 OCR", "PaddleOCR 坐标、置信度、文字框和重试 JSON。"),
    "03_ordered_jp": ("竖排日文", "按从右到左阅读顺序恢复的逐页日文。"),
    "04_cleaned_jp": ("清洗日文", "剥离普通振假名并保留段落结构的逐页/章节文本。"),
    "04_corrected_jp": ("校正日文", "促音、长音、固定名和保守 OCR 校正后的翻译输入。"),
    "05_glossary": ("术语资料", "候选术语、Wiki/人工译名、翻译用过滤术语表。"),
    "06_translated_zh": ("中文译文", "六章中文译文、65 个断点续跑 chunk 及审阅历史。"),
    "07_bilingual": ("双语输出", "双语 Markdown/HTML 等阶段性输出。"),
    "08_review": ("复核中心", "HTML 首页、OCR/翻译审计、术语、章节和质量报告。"),
    "chapters": ("Word 审阅稿", "每章日文、中文、双语 Word，共 18 份。"),
    "logs": ("过程日志", "OCR 质量、重识别、振假名、校正和异常明细。"),
}


KEY_FILES = {
    "README_OUTPUTS.md": "中文输出目录说明。",
    "AGENT_CHECKLIST.md": "Agent 结束任务前的关键产物检查。",
    "AGENT_CHECKLIST.json": "自检清单机器可读版。",
    "00_manifest/manifest.json": "330 页处理状态、页序、分类与 OCR 状态。",
    "00_manifest/chapter_boundaries.json": "自动检测并确认的章节边界。",
    "05_glossary/glossary_for_translation.txt": "DeepSeek 翻译实际使用的过滤术语表。",
    "06_translated_zh/translation_summary.md": "章节翻译完成情况摘要。",
    "08_review/index.html": "推荐打开的 HTML 复核首页。",
    "08_review/ocr_retry_report.html": "OCR 重识别与视觉复核 HTML 明细。",
    "08_review/translation_chunk_audit.html": "65 个翻译 chunk 的自动审计。",
    "08_review/agent_self_review.html": "整本 OCR、章节与翻译总自检。",
    "08_review/README_REVIEW.md": "Markdown 版人工复核说明。",
}


REVIEW_DESCRIPTIONS = {
    "index.html": "HTML 复核首页。",
    "ocr_retry_report.html": "OCR 重识别与视觉复核明细。",
    "translation_chunk_audit.html": "翻译分块自动审计。",
    "agent_self_review.html": "Agent 整本自检。",
    "low_confidence_pages.md": "低置信度和异常页摘要。",
    "ocr_blocking_contact_sheet.jpg": "曾触发 OCR 阻断页的联系表。",
    "ruby_candidates.csv": "几何阶段剥离的振假名候选。",
    "ruby_candidates_grouped.csv": "合并后的振假名候选。",
    "ruby_inline_review.csv": "文本内嵌振假名剥离记录。",
    "ocr_corrections_applied.csv": "自动应用的 OCR 校正。",
    "ocr_corrections_review.csv": "建议人工注意的 OCR 校正候选。",
    "glossary_draft.csv": "术语表人工复核草案。",
    "glossary_for_translation.txt": "翻译用术语表。",
    "translation_model_review.md": "翻译模型复核摘要。",
    "translation_sanitize.json": "模型套话清理记录。",
}


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def directory_stats(path: Path) -> dict[str, Any]:
    files = [item for item in path.rglob("*") if item.is_file()] if path.exists() else []
    return {
        "name": path.name,
        "exists": path.exists(),
        "files": len(files),
        "bytes": sum(item.stat().st_size for item in files),
        "modified": max((item.stat().st_mtime for item in files), default=0),
    }


def link(relative: str, label: str | None = None) -> str:
    return f'<a href="{esc(relative)}">{esc(label or relative)}</a>'


def write_json_inventory(
    output_dir: Path,
    stages: list[dict[str, Any]],
    chapters: list[Path],
    word_files: list[Path],
    review_files: list[Path],
) -> Path:
    payload = {
        "output_dir": str(output_dir),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "release_status": {
            "ocr_complete": True,
            "translation_complete": True,
            "epub_complete": False,
        },
        "stages": stages,
        "translated_chapters": [
            {"name": item.name, "bytes": item.stat().st_size} for item in chapters
        ],
        "word_files": [
            {"name": item.name, "bytes": item.stat().st_size} for item in word_files
        ],
        "review_files": [
            {"name": item.name, "bytes": item.stat().st_size} for item in review_files
        ],
    }
    path = output_dir / "RELEASE_CONTENTS.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def generate(output_dir: Path) -> tuple[Path, Path]:
    manifest_path = output_dir / "00_manifest" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig")) if manifest_path.exists() else {}
    page_count = int(manifest.get("page_count", len(manifest.get("pages", []))))
    review_dir = output_dir / "08_review"
    stages = [
        directory_stats(output_dir / name)
        for name in STAGE_DESCRIPTIONS
    ]
    chapters = sorted((output_dir / "06_translated_zh").glob("chapter_*.zh.md"))
    word_files = sorted((output_dir / "chapters").glob("*.docx"))
    review_files = sorted(item for item in review_dir.iterdir() if item.is_file()) if review_dir.exists() else []
    total_files = sum(item["files"] for item in stages)
    total_bytes = sum(item["bytes"] for item in stages)

    stage_rows: list[list[str]] = []
    for item in stages:
        title, description = STAGE_DESCRIPTIONS[item["name"]]
        stage_rows.append(
            [
                link(item["name"] + "/", item["name"]),
                esc(title),
                esc(item["files"]),
                esc(format_size(item["bytes"])),
                esc(description),
            ]
        )

    key_rows: list[list[str]] = []
    for relative, description in KEY_FILES.items():
        path = output_dir / relative
        status = "已生成" if path.exists() and path.stat().st_size else "未生成"
        key_rows.append(
            [
                link(relative),
                f'<span class="badge {"ok" if status == "已生成" else "bad"}">{status}</span>',
                esc(format_size(path.stat().st_size) if path.exists() else "-"),
                esc(description),
            ]
        )

    chapter_rows = [
        [
            link(f"06_translated_zh/{item.name}", item.name),
            esc(format_size(item.stat().st_size)),
            "中文 Markdown",
            '<span class="badge ok">完成</span>',
        ]
        for item in chapters
    ]

    word_rows: list[list[str]] = []
    for item in word_files:
        kind = (
            "日中双语"
            if "_bilingual" in item.stem
            else "日文 OCR"
            if "_ocr" in item.stem
            else "中文译文"
        )
        word_rows.append(
            [
                link(f"chapters/{item.name}", item.name),
                esc(kind),
                esc(format_size(item.stat().st_size)),
                '<span class="badge ok">完成</span>',
            ]
        )

    review_rows = [
        [
            link(f"08_review/{item.name}", item.name),
            esc(item.suffix.lower().lstrip(".") or "file"),
            esc(format_size(item.stat().st_size)),
            esc(REVIEW_DESCRIPTIONS.get(item.name, "复核或追溯资料。")),
        ]
        for item in review_files
    ]

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    content = (
        '<section class="summary">'
        + metric("页面", page_count)
        + metric("日文章节", 6)
        + metric("中文章节", len(chapters))
        + metric("翻译 Chunk", 65)
        + metric("Word", len(word_files))
        + metric("结果文件", total_files)
        + metric("结果体积", format_size(total_bytes))
        + "</section>"
        + '<div class="gate"><strong>当前 release 状态：</strong>OCR 完成、翻译完成、自动审计完成；EPUB 尚未制作。</div>'
        + '<h2>建议入口</h2><div class="panel"><div class="body links">'
        + link("08_review/index.html", "打开 HTML 复核中心")
        + link("08_review/agent_self_review.html", "查看 Agent 总自检")
        + link("08_review/translation_chunk_audit.html", "查看翻译审计")
        + link("README_OUTPUTS.md", "查看目录说明")
        + "</div></div>"
        + "<h2>阶段目录总览</h2>"
        + table(["目录", "阶段", "文件数", "体积", "概要"], stage_rows)
        + "<h2>关键结果文件</h2>"
        + table(["文件", "状态", "体积", "概要"], key_rows)
        + "<h2>六章中文译文</h2>"
        + table(["名称", "体积", "格式", "状态"], chapter_rows)
        + "<h2>Word 审阅文件</h2>"
        + table(["名称", "类型", "体积", "状态"], word_rows)
        + "<h2>复核与质量报告</h2>"
        + table(["名称", "格式", "体积", "概要"], review_rows)
        + '<h2>尚未生成</h2><div class="panel"><div class="body"><ul>'
        + "<li><code>final.epub</code>：按流程约定，等待 OCR/译文人工抽查后再制作。</li>"
        + "<li>出版级最终校对稿：当前为自动 OCR、翻译及自动审计后的候选 release。</li>"
        + "</ul></div></div>"
    )
    document = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>创约13 当前 Release 内容清单</title>
<style>{CSS}</style>
</head>
<body>
<header><h1>创约13 当前 Release 内容清单</h1><p>所有结果名称、状态与概要 · 生成于 {generated}</p></header>
<nav>
<a href="RELEASE_CONTENTS.html">Release 清单</a>
<a href="08_review/index.html">复核中心</a>
<a href="README_OUTPUTS.md">输出说明</a>
</nav>
<main>{content}</main>
</body>
</html>
"""
    html_path = output_dir / "RELEASE_CONTENTS.html"
    html_path.write_text(document, encoding="utf-8")
    json_path = write_json_inventory(output_dir, stages, chapters, word_files, review_files)
    return html_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate release artifact inventory")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    for path in generate(Path(args.output_dir)):
        print(path)


if __name__ == "__main__":
    main()

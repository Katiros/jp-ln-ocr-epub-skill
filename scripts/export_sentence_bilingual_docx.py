#!/usr/bin/env python3
"""Export sentence-aligned Japanese/Chinese pairs to chapter and combined DOCX."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from docx import Document  # type: ignore
from docx.enum.style import WD_STYLE_TYPE  # type: ignore
from docx.enum.text import WD_BREAK  # type: ignore
from docx.oxml import OxmlElement  # type: ignore
from docx.oxml.ns import qn  # type: ignore
from docx.shared import Cm, Pt  # type: ignore


RUBY_RE = re.compile(r"<ruby>(.*?)<rt>(.*?)</rt></ruby>", re.I | re.S)
HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)


def set_east_asia_font(element: Any, font_name: str) -> None:
    fonts = element.get_or_add_rFonts()
    fonts.set(qn("w:ascii"), font_name)
    fonts.set(qn("w:hAnsi"), font_name)
    fonts.set(qn("w:eastAsia"), font_name)


def ensure_style(
    document: Document,
    name: str,
    font_name: str,
    size: float,
    after: float,
    keep_with_next: bool = False,
) -> None:
    styles = document.styles
    style = styles[name] if name in styles else styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    style.font.name = font_name
    style.font.size = Pt(size)
    set_east_asia_font(style.element.get_or_add_rPr(), font_name)
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(after)
    style.paragraph_format.line_spacing = 1.5
    style.paragraph_format.keep_with_next = keep_with_next
    style.paragraph_format.widow_control = True


def setup_document(document: Document) -> None:
    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(3.175)
    section.right_margin = Cm(3.175)
    ensure_style(document, "JP Sentence", "Yu Mincho", 11, 0, keep_with_next=True)
    ensure_style(document, "ZH Sentence", "Microsoft YaHei", 11, 7)
    ensure_style(document, "Pair Note", "Microsoft YaHei", 8.5, 4)
    normal = document.styles["Normal"]
    normal.paragraph_format.line_spacing = 1.5
    for heading_name in ("Title", "Heading 1", "Heading 2"):
        style = document.styles[heading_name]
        set_east_asia_font(style.element.get_or_add_rPr(), "Microsoft YaHei")


def ruby_run(text: str, reading: str, base_font: str) -> Any:
    ruby = OxmlElement("w:ruby")
    ruby_pr = OxmlElement("w:rubyPr")
    align = OxmlElement("w:rubyAlign")
    align.set(qn("w:val"), "center")
    ruby_pr.append(align)
    hps = OxmlElement("w:hps")
    hps.set(qn("w:val"), "16")
    ruby_pr.append(hps)
    hps_raise = OxmlElement("w:hpsRaise")
    hps_raise.set(qn("w:val"), "18")
    ruby_pr.append(hps_raise)
    hps_base = OxmlElement("w:hpsBaseText")
    hps_base.set(qn("w:val"), "22")
    ruby_pr.append(hps_base)
    ruby.append(ruby_pr)

    rt = OxmlElement("w:rt")
    rt_run = OxmlElement("w:r")
    rt_pr = OxmlElement("w:rPr")
    rt_fonts = OxmlElement("w:rFonts")
    for key in ("w:ascii", "w:hAnsi", "w:eastAsia"):
        rt_fonts.set(qn(key), "Microsoft YaHei")
    rt_pr.append(rt_fonts)
    rt_size = OxmlElement("w:sz")
    rt_size.set(qn("w:val"), "16")
    rt_pr.append(rt_size)
    rt_run.append(rt_pr)
    rt_text = OxmlElement("w:t")
    rt_text.text = reading
    rt_run.append(rt_text)
    rt.append(rt_run)
    ruby.append(rt)

    base = OxmlElement("w:rubyBase")
    base_run = OxmlElement("w:r")
    base_pr = OxmlElement("w:rPr")
    base_fonts = OxmlElement("w:rFonts")
    for key in ("w:ascii", "w:hAnsi", "w:eastAsia"):
        base_fonts.set(qn(key), base_font)
    base_pr.append(base_fonts)
    base_size = OxmlElement("w:sz")
    base_size.set(qn("w:val"), "22")
    base_pr.append(base_size)
    base_run.append(base_pr)
    base_text = OxmlElement("w:t")
    base_text.text = text
    base_run.append(base_text)
    base.append(base_run)
    ruby.append(base)
    return ruby


def add_rich_text(paragraph: Any, text: str, font_name: str) -> None:
    position = 0
    for match in RUBY_RE.finditer(text):
        if match.start() > position:
            run = paragraph.add_run(text[position : match.start()])
            run.font.name = font_name
            set_east_asia_font(run._element.get_or_add_rPr(), font_name)
        paragraph._p.append(ruby_run(match.group(1), match.group(2), font_name))
        position = match.end()
    if position < len(text):
        run = paragraph.add_run(text[position:])
        run.font.name = font_name
        set_east_asia_font(run._element.get_or_add_rPr(), font_name)


def chapter_title(output_dir: Path, chapter_name: str) -> str:
    source = output_dir / "04_corrected_jp" / f"{chapter_name}.jp.md"
    if source.exists():
        match = HEADING.search(source.read_text(encoding="utf-8"))
        if match:
            return match.group(1).strip()
    number = int(chapter_name.rsplit("_", 1)[1])
    return f"第 {number} 章"


def load_chapter_pairs(alignment_root: Path, chapter_name: str) -> list[dict[str, Any]]:
    chapter_dir = alignment_root / chapter_name
    pairs: list[dict[str, Any]] = []
    for path in sorted(chapter_dir.glob("chunk_*.alignment.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        pairs.extend(data.get("materialized", []))
    return pairs


def add_chapter(
    document: Document,
    title: str,
    pairs: list[dict[str, Any]],
    add_page_break: bool,
) -> None:
    if add_page_break:
        document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    document.add_heading(title, level=1)
    for pair in pairs:
        jp = document.add_paragraph(style="JP Sentence")
        add_rich_text(jp, str(pair["jp"]), "Yu Mincho")
        zh = document.add_paragraph(style="ZH Sentence")
        add_rich_text(zh, str(pair["zh"]), "Microsoft YaHei")


def save_document(document: Document, path: Path, title: str) -> None:
    document.core_properties.title = title
    document.core_properties.subject = "Japanese-Chinese sentence-aligned light novel review"
    document.core_properties.author = "jp-ln-ocr-epub pipeline"
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export sentence-aligned bilingual DOCX")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--book-title", default="")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    book_title = args.book_title.strip() or output_dir.name
    alignment_root = output_dir / "07_bilingual" / "sentence_alignment"
    chapter_names = sorted(path.name for path in alignment_root.glob("chapter_*") if path.is_dir())
    if not chapter_names:
        raise SystemExit(f"No sentence alignment data found in {alignment_root}")

    chapter_dir = output_dir / "chapters"
    summary_rows: list[dict[str, Any]] = []
    combined = Document()
    setup_document(combined)
    combined.add_heading(f"{book_title} 中日逐句对译", level=0)

    for chapter_index, chapter_name in enumerate(chapter_names):
        pairs = load_chapter_pairs(alignment_root, chapter_name)
        if not pairs:
            raise SystemExit(f"No aligned pairs found for {chapter_name}")
        title = chapter_title(output_dir, chapter_name)
        number = int(chapter_name.rsplit("_", 1)[1])
        document = Document()
        setup_document(document)
        document.add_heading(f"{title} 中日逐句对译", level=0)
        add_chapter(document, title, pairs, add_page_break=False)
        chapter_path = chapter_dir / f"ch{number:03d}_sentence_bilingual.docx"
        save_document(document, chapter_path, f"{title} 中日逐句对译")
        add_chapter(combined, title, pairs, add_page_break=chapter_index > 0)
        summary_rows.append(
            {
                "chapter": chapter_name,
                "title": title,
                "pairs": len(pairs),
                "output": str(chapter_path),
            }
        )
        print(chapter_path)

    combined_path = chapter_dir / f"{book_title}_中日逐句对译.docx"
    save_document(combined, combined_path, f"{book_title} 中日逐句对译")
    print(combined_path)

    summary = {
        "book_title": book_title,
        "chapters": summary_rows,
        "total_pairs": sum(row["pairs"] for row in summary_rows),
        "combined_output": str(combined_path),
    }
    summary_path = alignment_root / "sentence_bilingual_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_lines = [
        "# 中日逐句对译输出",
        "",
        f"- 章节：{len(summary_rows)}",
        f"- 对译单元：{summary['total_pairs']}",
        f"- 合并稿：{combined_path}",
        "",
    ]
    for row in summary_rows:
        md_lines.append(f"- {row['chapter']}：{row['pairs']} 对，{row['output']}")
    (alignment_root / "sentence_bilingual_summary.md").write_text(
        "\n".join(md_lines) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

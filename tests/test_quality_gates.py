from __future__ import annotations

import sys
import csv
import tempfile
import json
import unittest
from pathlib import Path

from docx import Document

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from audit_translation_chunks import audit_pair
from align_bilingual_chunks import strip_leading_title_units, validate_pairs
from export_sentence_bilingual_docx import add_rich_text, setup_document
from repair_bilingual_alignment import recursive_align
from retry_low_confidence_ocr import is_better, text_plausibility
from translate_chapters_deepseek import select_glossary
from sync_ocr_review_state import sync_report
from write_review_html import generate
from write_release_inventory import generate as generate_release_inventory


class QualityGateTests(unittest.TestCase):
    def test_recursive_alignment_single_side_terminal(self) -> None:
        pairs, splits = recursive_align(
            ["jp1", "jp2", "jp3"],
            ["zh1"],
            "unused",
            "unused",
            "unused",
            1,
        )
        self.assertEqual(pairs, [{"jp": [1, 2, 3], "zh": [1]}])
        self.assertEqual(splits, [])

    def test_alignment_validation_and_title_cleanup(self) -> None:
        units = ["第一章 一変", "Magician, Witch and Wizard", "雨の音が消えた。"]
        self.assertEqual(strip_leading_title_units(units), ["雨の音が消えた。"])
        valid = validate_pairs(
            {"pairs": [{"jp": [1, 2], "zh": [1]}, {"jp": [3], "zh": [2]}]},
            3,
            2,
        )
        self.assertEqual(len(valid), 2)
        with self.assertRaises(ValueError):
            validate_pairs({"pairs": [{"jp": [1, 1], "zh": [1]}]}, 2, 1)

    def test_word_ruby_is_written_as_ooxml(self) -> None:
        document = Document()
        setup_document(document)
        paragraph = document.add_paragraph(style="ZH Sentence")
        add_rich_text(
            paragraph,
            "<ruby>携光者<rt>路西法</rt></ruby>",
            "Microsoft YaHei",
        )
        xml = paragraph._p.xml
        self.assertIn("w:ruby", xml)
        self.assertIn("携光者", xml)
        self.assertIn("路西法", xml)

    def test_model_commentary_is_hard_failure(self) -> None:
        source = "\u4e0a\u6761\u306f\u96fb\u8eca\u306e\u5c4b\u6839\u3067\u547b\u3044\u305f\u3002"
        translation = "\u4ee5\u4e0b\u662f\u8fd9\u6bb5\u5185\u5bb9\u7684\u7ffb\u8bd1\uff1a\n\u4e0a\u6761\u5728\u7535\u8f66\u9876\u4e0a\u547b\u541f\u3002"
        result = audit_pair(source, translation)
        self.assertEqual(result["status"], "fail")
        self.assertIn("model_meta_commentary", result["flags"])

    def test_one_long_copied_source_line_is_failure(self) -> None:
        source = "\u4e0a\u6761\u306f" + "\u3053\u3053\u3067\u8ae6\u3081\u3066\u3044\u3089\u308c\u308b\u304b\u3002" * 12
        result = audit_pair(source, source)
        self.assertEqual(result["status"], "fail")
        self.assertIn("source_lines_copied", result["flags"])

    def test_page_marker_difference_is_warning_only(self) -> None:
        source = "<!-- page 10 -->\n\u96fb\u8eca\u306f\u8d70\u308b\u3002"
        result = audit_pair(
            source,
            "\u7535\u8f66\u7ee7\u7eed\u5954\u9a70\uff0c\u4e0a\u6761\u4ecd\u7136\u6ca1\u6709\u653e\u5f03\u3002",
        )
        self.assertEqual(result["status"], "warn")
        self.assertEqual(result["flags"], "page_markers_changed")

    def test_glossary_is_filtered_to_current_chunk(self) -> None:
        glossary = (
            "\u4e0a\u6761 \u2192 \u4e0a\u6761\u5f53\u9ebb\n"
            "\u4e00\u65b9\u901a\u884c \u2192 \u4e00\u65b9\u901a\u884c\n"
            "<ruby>\u59a8\u3052\u308b\u8005<rt>\u30b5\u30bf\u30f3</rt></ruby> \u2192 X"
        )
        selected = select_glossary(
            glossary,
            "\u4e0a\u6761\u306f\u59a8\u3052\u308b\u8005\u3092\u898b\u305f\u3002",
        )
        self.assertIn("\u4e0a\u6761 \u2192", selected)
        self.assertIn("<ruby>", selected)
        self.assertNotIn("\u4e00\u65b9\u901a\u884c", selected)

    def test_ocr_plausibility_rejects_longer_noise(self) -> None:
        good = text_plausibility("\u4e0a\u6761\u306f\u96fb\u8eca\u306e\u5c4b\u6839\u3067\u547b\u3044\u305f\u3002")
        bad = text_plausibility("\ufffd\ufffd???@@@ abc abc abc")
        self.assertGreater(good, bad + 0.25)
        baseline = {
            "char_count": 300,
            "score": 250,
            "mean_confidence": 0.88,
            "text_plausibility": 0.98,
        }
        noisy = {
            "char_count": 350,
            "score": 260,
            "mean_confidence": 0.86,
            "text_plausibility": 0.70,
        }
        self.assertFalse(is_better(noisy, baseline))
    def test_retry_report_reconciles_explicit_manifest_review(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as temp_dir:
            report = Path(temp_dir) / "ocr_retry_report.csv"
            fields = ["page", "status", "decision", "review_note"]
            with report.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerow(
                    {
                        "page": "0026",
                        "status": "blocking_review",
                        "decision": "",
                        "review_note": "",
                    }
                )
            pages = {
                "0026": {
                    "index": 26,
                    "ocr_blocking_review": False,
                    "ocr_retry_status": "accept",
                    "visual_ocr_review": True,
                    "visual_ocr_note": "checked against source image",
                }
            }
            self.assertEqual(sync_report(report, pages), 1)
            with report.open("r", encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row["status"], "accepted")
            self.assertEqual(row["decision"], "accept")
            self.assertEqual(row["review_note"], "checked against source image")
    def test_html_review_reports_are_generated(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as temp_dir:
            output = Path(temp_dir)
            review = output / "08_review"
            manifest_dir = output / "00_manifest"
            manifest_dir.mkdir()
            review.mkdir()
            (manifest_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "pages": [
                            {
                                "index": 1,
                                "kind": "body",
                                "ocr_blocking_review": False,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (review / "agent_self_review.json").write_text(
                json.dumps(
                    {
                        "chapters": [
                            {
                                "chapter": "chapter_01",
                                "jp": {"chars": 100},
                                "zh": {
                                    "exists": True,
                                    "chars": 90,
                                    "kana_count": 0,
                                    "ocr_note_count": 0,
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with (review / "ocr_retry_report.csv").open(
                "w", encoding="utf-8-sig", newline=""
            ) as handle:
                writer = csv.DictWriter(handle, fieldnames=["page", "status"])
                writer.writeheader()
                writer.writerow({"page": "0001", "status": "accepted"})
            with (review / "translation_chunk_audit.csv").open(
                "w", encoding="utf-8-sig", newline=""
            ) as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["chapter", "chunk", "status", "flags"],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "chapter": "chapter_01",
                        "chunk": "chunk_0001",
                        "status": "pass",
                        "flags": "",
                    }
                )
            paths = generate(output)
            self.assertEqual(len(paths), 4)
            for path in paths:
                content = path.read_text(encoding="utf-8")
                self.assertIn("<!doctype html>", content)
                self.assertIn('lang="zh-CN"', content)
                self.assertGreater(len(content), 1000)
            index = (review / "index.html").read_text(encoding="utf-8")
            self.assertIn("\u81ea\u52a8\u95e8\u69db\u901a\u8fc7", index)
            self.assertIn("translation_chunk_audit.html", index)

            release_html, release_json = generate_release_inventory(output)
            self.assertTrue(release_html.exists())
            self.assertTrue(release_json.exists())
            self.assertIn("EPUB 尚未制作", release_html.read_text(encoding="utf-8"))
            release_data = json.loads(release_json.read_text(encoding="utf-8"))
            self.assertFalse(release_data["release_status"]["epub_complete"])
            self.assertEqual(release_data["release_status"]["translation_complete"], True)

if __name__ == "__main__":
    unittest.main()

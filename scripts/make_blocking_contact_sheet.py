#!/usr/bin/env python3
"""Create a contact sheet for OCR blocking pages."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw


def main() -> None:
    parser = argparse.ArgumentParser(description="Create OCR blocking contact sheet")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    manifest = json.loads((output_dir / "00_manifest" / "manifest.json").read_text(encoding="utf-8"))
    items = [page for page in manifest["pages"] if page.get("ocr_blocking_review")]
    thumb_w, thumb_h = 220, 320
    cols = 4
    rows = max(1, (len(items) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * thumb_w, rows * thumb_h), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for i, page in enumerate(items):
        img = Image.open(page["abs_path"]).convert("RGB")
        img.thumbnail((thumb_w, thumb_h - 36))
        base_x = (i % cols) * thumb_w
        base_y = (i // cols) * thumb_h
        x = base_x + (thumb_w - img.width) // 2
        y = base_y + 30
        sheet.paste(img, (x, y))
        label = f"{int(page['index']):04d} conf={page.get('mean_confidence')} chars={page.get('char_count')}"
        draw.text((base_x + 6, base_y + 6), label, fill=(0, 0, 0))
    path = output_dir / "08_review" / "ocr_blocking_contact_sheet.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, quality=92)
    print(path)


if __name__ == "__main__":
    main()

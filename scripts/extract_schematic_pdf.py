#!/usr/bin/env python3
"""Extract text and schematic-analysis hints from an EDA schematic PDF."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Iterable

try:
    from pypdf import PdfReader
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("Missing dependency: pypdf. Install pypdf or use the Codex bundled Python runtime.") from exc

POWER_RE = re.compile(r"\b(?:GND|VSS|VDD|VDDA|VSSA|VBAT|VBUS|VIN|VOUT|VCC|VSWD|[0-9]+(?:\.[0-9]+)?V)\b", re.I)
PIN_RE = re.compile(r"\bP[A-K][0-9]{1,2}\b|\bP[A-K]\[[0-9]+\.\.[0-9]+\]\b|\b(?:BOOT0|BOOT1|NRST|SWDIO|SWCLK)\b", re.I)
BUS_RE = re.compile(r"\b(?:I2C|I\u00b2C|SPI|UART|USART|USB|SWD|JTAG|CAN|ADC|PWM|GPIO|TYPE-C|TX|RX|SDA|SCL|MISO|MOSI|SCK)\b", re.I)
REFDES_RE = re.compile(r"\b(?:U|R|C|L|D|Q|J|Y|SW|TP|F|K|P|CN|BT|LED|KEY)\d+[A-Z]?\b", re.I)
PART_RE = re.compile(
    r"\b(?:STM32[A-Z0-9]+|CH\d+[A-Z0-9]*|DRV\d+|AP\d+[A-Z0-9.-]*|AO\d+[A-Z0-9]*|"
    r"MMDT\d+|SS\d+|FR\d+|CR\d+|HC-SR\d+|TCRT\d+|AHT\d+|DHT\d+|CH\d+|"
    r"WS\d+[A-Z0-9]*|CH\d+[A-Z0-9]*|MSK\d+|EC\d+|OLED|RELAY|SERVO|BLUETOOTH|TYPE-C)\b",
    re.I,
)
PERIPHERAL_TERMS = [
    "potentiometer", "ntc", "temperature", "sensor", "key", "button", "rgb", "led", "relay",
    "motor", "servo", "ultrasonic", "buzzer", "bluetooth", "rotary", "encoder", "oled",
    "display", "usb", "type-c", "uart", "usart", "ch343", "ws2812", "tcrt", "aht20", "dht20",
    "adc", "gpio", "swd", "st-link", "boot", "power", "battery", "\u6676\u632f", "\u6309\u952e", "\u7535\u6e90", "\u6e29\u5ea6",
    "\u4f20\u611f\u5668", "\u7ee7\u7535\u5668", "\u7535\u673a", "\u8235\u673a", "\u8d85\u58f0\u6ce2", "\u8702\u9e23\u5668", "\u84dd\u7259", "\u65cb\u8f6c\u7f16\u7801\u5668", "\u663e\u793a\u5c4f",
    "\u53ef\u5bfb\u5740", "\u4e32\u53e3", "\u4e0b\u8f7d", "\u63a5\u53e3", "\u7535\u4f4d\u5668", "\u5faa\u8ff9", "\u5f69\u706f",
]
WARNING_TERMS = [
    "caution", "danger", "warning", "must", "enable internal pullup", "open-drain", "5v tolerance",
    "\u5371\u9669", "\u5fc5\u987b", "\u4e0a\u62c9", "\u5f00\u6f0f", "\u8010\u53d7", "\u9ad8\u538b", "pwm", "\u81f4\u547d",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract schematic PDF text and candidate context.")
    parser.add_argument("--input", required=True, help="PDF URL or local path.")
    parser.add_argument("--out", required=True, help="Directory for pdf_text.md and pdf_context.json.")
    parser.add_argument(
        "--render-pages",
        action="store_true",
        help="Render PDF pages to PNG files for visual schematic review when pypdfium2 is installed.",
    )
    parser.add_argument("--render-scale", type=float, default=2.0, help="Scale factor for rendered page images.")
    return parser.parse_args()


def is_url(value: str) -> bool:
    parsed = urllib.parse.urlparse(value)
    return parsed.scheme in {"http", "https"}


def prepare_pdf(source: str, out_dir: Path) -> tuple[Path, list[str]]:
    warnings: list[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "source.pdf"

    if is_url(source):
        request = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0 schematic-pdf-extractor"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                target.write_bytes(response.read())
        except Exception as exc:  # pragma: no cover - depends on network
            raise SystemExit(f"Failed to download PDF URL: {exc}") from exc
        warnings.append("Input was downloaded from URL to source.pdf.")
        return target, warnings

    path = Path(source).expanduser().resolve()
    if not path.exists():
        raise SystemExit(f"Input PDF does not exist: {path}")
    if path.suffix.lower() != ".pdf":
        warnings.append(f"Input extension is '{path.suffix}', expected .pdf.")
    if path != target:
        shutil.copyfile(path, target)
    return target, warnings


def normalize_text(text: str) -> str:
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def unique_top(values: Iterable[str], limit: int = 40) -> list[str]:
    cleaned = [v.strip() for v in values if v and v.strip()]
    counts = Counter(cleaned)
    return [item for item, _ in counts.most_common(limit)]


def candidate_lines(page_texts: list[dict[str, object]], terms: list[str], limit: int = 80) -> list[dict[str, object]]:
    hits: list[dict[str, object]] = []
    seen = set()
    lowered_terms = [term.lower() for term in terms]
    for page in page_texts:
        page_num = int(page["page"])
        for line in str(page["text"]).splitlines():
            lower = line.lower()
            if any(term in lower for term in lowered_terms):
                key = (page_num, line)
                if key not in seen:
                    hits.append({"page": page_num, "text": line})
                    seen.add(key)
            if len(hits) >= limit:
                return hits
    return hits


def page_title_candidates(text: str, limit: int = 8) -> list[str]:
    lines = text.splitlines()
    candidates: list[str] = []
    for line in lines[:40]:
        if 3 <= len(line) <= 80 and not line.startswith(("PI", "PO", "CO")):
            candidates.append(line)
    return candidates[:limit]


def infer_page_role(text: str) -> str:
    lower = text.lower()
    if "table of contents" in lower or "peripheral list" in lower or "\u76ee\u5f55" in text:
        return "overview"
    if "stm32" in lower or "st-link" in lower or "boot0" in lower or "\u6700\u5c0f\u7cfb\u7edf" in text:
        return "mcu"
    if "power supply" in lower or "anti-backflow" in lower or "\u7535\u6e90" in text:
        return "power"
    if "peripheral" in lower or "\u529f\u80fd\u5916\u8bbe" in text:
        return "peripheral"
    return "unknown"


def page_signal_candidates(text: str, limit: int = 80) -> list[str]:
    values: list[str] = []
    values.extend(PIN_RE.findall(text))
    values.extend(BUS_RE.findall(text))
    values.extend(POWER_RE.findall(text))
    return unique_top([value.upper() for value in values], limit)


def visual_review_targets(pages: list[dict[str, object]]) -> list[dict[str, object]]:
    targets: list[dict[str, object]] = []
    for page in pages:
        text = str(page["text"])
        role = infer_page_role(text)
        warning_hits = candidate_lines([page], WARNING_TERMS, 20)
        if role in {"peripheral", "mcu", "power"} or warning_hits:
            targets.append(
                {
                    "page": page["page"],
                    "role": role,
                    "reason": "review visual layout for pin adjacency, labels, warnings, and schematic grouping",
                    "title_candidates": page_title_candidates(text, 5),
                    "signals": page_signal_candidates(text, 40),
                    "warnings": warning_hits,
                }
            )
    return targets


def extract_pdf(pdf_path: Path) -> tuple[list[dict[str, object]], list[str]]:
    warnings: list[str] = []
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        raise SystemExit(f"Failed to read PDF: {exc}") from exc

    pages: list[dict[str, object]] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = normalize_text(page.extract_text() or "")
        except Exception as exc:  # pragma: no cover - parser-specific
            text = ""
            warnings.append(f"Page {index}: text extraction failed: {exc}")
        pages.append({"page": index, "char_count": len(text), "line_count": len(text.splitlines()), "text": text})
    return pages, warnings


def render_pages(pdf_path: Path, out_dir: Path, scale: float, warnings: list[str]) -> list[dict[str, object]]:
    try:
        import pypdfium2 as pdfium
    except ImportError:
        warnings.append("Page rendering skipped: optional dependency pypdfium2 is not installed.")
        return []

    image_dir = out_dir / "page_images"
    image_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[dict[str, object]] = []
    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
        for index, page in enumerate(pdf, start=1):
            bitmap = page.render(scale=scale).to_pil()
            path = image_dir / f"page_{index}.png"
            bitmap.save(path)
            rendered.append(
                {
                    "page": index,
                    "path": str(path),
                    "width": bitmap.width,
                    "height": bitmap.height,
                    "scale": scale,
                }
            )
    except Exception as exc:  # pragma: no cover - renderer-specific
        warnings.append(f"Page rendering failed: {exc}")
    return rendered


def build_context(
    source: str,
    pdf_path: Path,
    pages: list[dict[str, object]],
    warnings: list[str],
    rendered_pages: list[dict[str, object]],
) -> dict[str, object]:
    full_text = "\n".join(str(page["text"]) for page in pages)
    page_count = len(pages)
    pages_with_text = sum(1 for page in pages if int(page["char_count"]) > 40)
    total_chars = sum(int(page["char_count"]) for page in pages)
    coverage = pages_with_text / page_count if page_count else 0

    if total_chars < 200 or coverage < 0.25:
        quality = "low"
        warnings.append("Text extraction quality is low; this may be a scanned PDF or image-only schematic.")
    elif total_chars < 1500 or coverage < 0.7:
        quality = "medium"
    else:
        quality = "high"

    first_lines: list[str] = []
    for page in pages[:2]:
        first_lines.extend(str(page["text"]).splitlines()[:20])

    return {
        "source": source,
        "source_pdf": str(pdf_path),
        "page_count": page_count,
        "pages_with_text": pages_with_text,
        "text_characters": total_chars,
        "text_coverage_ratio": round(coverage, 3),
        "extraction_quality": quality,
        "title_candidates": unique_top(first_lines, 20),
        "component_ref_candidates": unique_top(REFDES_RE.findall(full_text), 80),
        "part_or_module_candidates": unique_top(PART_RE.findall(full_text), 80),
        "power_net_candidates": unique_top([v.upper() for v in POWER_RE.findall(full_text)], 60),
        "pin_or_signal_candidates": unique_top([v.upper() for v in PIN_RE.findall(full_text)], 120),
        "bus_or_interface_candidates": unique_top([v.upper() for v in BUS_RE.findall(full_text)], 80),
        "peripheral_evidence_lines": candidate_lines(pages, PERIPHERAL_TERMS, 100),
        "warning_evidence_lines": candidate_lines(pages, WARNING_TERMS, 60),
        "rendered_pages": rendered_pages,
        "visual_review_targets": visual_review_targets(pages),
        "page_summaries": [
            {
                "page": page["page"],
                "role": infer_page_role(str(page["text"])),
                "title_candidates": page_title_candidates(str(page["text"]), 5),
                "signals": page_signal_candidates(str(page["text"]), 40),
                "char_count": page["char_count"],
                "line_count": page["line_count"],
            }
            for page in pages
        ],
        "warnings": warnings,
    }


def write_text_artifact(out_dir: Path, source: str, pages: list[dict[str, object]]) -> None:
    chunks = ["# PDF Extracted Text", "", f"Source: {source}", ""]
    for page in pages:
        chunks.extend([
            f"## Page {page['page']}",
            "",
            "```text",
            str(page["text"]) if page["text"] else "[No extractable text found on this page]",
            "```",
            "",
        ])
    (out_dir / "pdf_text.md").write_text("\n".join(chunks), encoding="utf-8")


def write_warnings(out_dir: Path, warnings: list[str]) -> None:
    if not warnings:
        return
    body = ["# Extraction Warnings", ""] + [f"- {warning}" for warning in warnings]
    (out_dir / "warnings.md").write_text("\n".join(body) + "\n", encoding="utf-8")


def write_visual_manifest(out_dir: Path, rendered_pages: list[dict[str, object]], context: dict[str, object]) -> None:
    if not rendered_pages:
        return
    manifest = {
        "rendered_pages": rendered_pages,
        "visual_review_targets": context["visual_review_targets"],
    }
    (out_dir / "visual_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()
    out_dir = Path(args.out).expanduser().resolve()
    pdf_path, warnings = prepare_pdf(args.input, out_dir)
    pages, extraction_warnings = extract_pdf(pdf_path)
    warnings.extend(extraction_warnings)
    rendered_pages = render_pages(pdf_path, out_dir, args.render_scale, warnings) if args.render_pages else []
    context = build_context(args.input, pdf_path, pages, warnings, rendered_pages)

    write_text_artifact(out_dir, args.input, pages)
    (out_dir / "pdf_context.json").write_text(json.dumps(context, ensure_ascii=False, indent=2), encoding="utf-8")
    write_visual_manifest(out_dir, rendered_pages, context)
    write_warnings(out_dir, list(context["warnings"]))

    print(json.dumps({
        "out_dir": str(out_dir),
        "page_count": context["page_count"],
        "pages_with_text": context["pages_with_text"],
        "extraction_quality": context["extraction_quality"],
        "rendered_pages": len(rendered_pages),
        "warnings": context["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

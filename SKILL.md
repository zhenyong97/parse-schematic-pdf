---
name: parse-schematic-pdf
description: Extract, visually review, and analyze electronic schematic PDFs from a URL or local file into an LLM-ready board brief. Use when Codex is asked to read circuit schematics, board schematic PDFs, MCU development board diagrams, power/interface/peripheral summaries, pin mapping checks, or to turn schematic evidence into structured Markdown for another model.
---

# Parse Schematic PDF

## Overview

Use this skill to turn a schematic PDF into a concise, evidence-backed board brief for LLM consumption. The target is functional peripheral analysis with visual review of schematic pages, not a complete netlist or full pin-by-pin electrical review.

## Workflow

1. Create a temporary output directory for extraction artifacts.
2. Run the bundled extractor on the user-provided URL or local PDF path:

```bash
python scripts/extract_schematic_pdf.py --input "<pdf-url-or-path>" --out "<work-dir>" --render-pages
```

If the Codex bundled Python runtime is available, prefer it because `pypdf` is usually installed there. Use `--render-pages` when `pypdfium2` is available so dense schematic pages can be visually checked. If URL download fails because network access is restricted, ask the user for a local PDF file or use an approved network-capable path.

3. Read `pdf_context.json` first to understand page count, extraction quality, candidate chips, power nets, pins, buses, and warnings.
4. If `visual_manifest.json` and `page_images/` exist, inspect the rendered pages listed in `visual_review_targets` before finalizing pin mappings, color channels, connector pin order, warnings, and nearby text relationships.
5. Read `pdf_text.md` and cite page-level evidence for every important conclusion.
6. Before writing the final answer, read `references/output_contract.md` and follow its required structure.

## Analysis Guidance

- Identify board name, product family, main controller, and schematic sheet organization from titles, page headers, table of contents, and large labels.
- Group conclusions by board function: power, MCU/minimum system, sensors, actuators, display, communications, debug/programming, connectors, and user inputs.
- Prefer explicit schematic evidence over part-name guesswork. Use short page references such as `p.3: "PB12 KEY 1"`.
- Treat labels like `PA0`, `PB12`, `SDA`, `SCL`, `U3_TX`, `VBUS`, `3.3V`, and `5V` as candidate nets or MCU pins, then verify them in nearby text before presenting them as connections.
- Treat dense peripheral pages as visually authoritative for adjacency-sensitive mappings. For example, verify whether `PA10` or `PA11` is `TRIG/ECHO`, which RGB channel maps to which pin, and whether a note applies to `PB15` or a nearby connector.
- Preserve electrical and firmware caveats from the schematic, such as no external pullup, 5V-tolerant pins, open-drain requirements, PWM-only buzzers, high-voltage warnings, boot jumpers, and I2C addresses.
- Use the Chinese placeholders defined in `references/output_contract.md` when the PDF text does not support a field. Do not invent missing pin mappings, IC models, or interfaces.
- If `pdf_context.json` reports low extraction quality or mostly empty pages, state that the PDF likely needs OCR/vision review and limit the brief to evidence actually extracted.

## Output

Produce a Chinese Markdown brief for another LLM by default, not a human marketing summary. If the user explicitly asks for another language, use that language instead. Keep it dense, structured, and evidence-backed. The required sections and table fields are defined in `references/output_contract.md`.

## Limitations

- This skill does not reconstruct a complete netlist from PDF geometry.
- Text-layer extraction works best with EDA-exported PDFs. Scanned PDFs require an OCR or vision-model follow-up.
- Nearby text in schematic PDFs can be noisy; mark low-confidence inferences explicitly.

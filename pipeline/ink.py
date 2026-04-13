"""
Ink annotation pipeline (proprietary).

The real implementation lives in a private repository. It uses Claude
(claude-sonnet-4) to analyze a PDF in three passes:

  Pass A — Global document scan: identifies the most important passages,
            assigns categories (key-insight, definition, evidence, etc.)
            and symbols (star, lightbulb, warning, etc.)
  Pass B — Per-page annotation: for each flagged page, resolves exact
            text spans and generates margin notes and highlight colors.
  Pass C — Executive summary: synthesizes a structured summary
            (focus, strongest moment, key takeaways) rendered as a
            cover page in the output PDF.

The rendered output is produced with ReportLab: each original page is
rasterized, laid out with margin columns, then highlights, double
underlines, symbols, and handwritten-style margin notes are drawn on top.
The result is a new PDF that looks like a brilliant study partner already
read and marked it up.

This stub preserves the public interface so server.py can import it.
Replace this file with your own annotation pipeline to make the agent functional.
"""

from __future__ import annotations


def annotate_pdf(
    pdf_bytes: bytes,
    filename: str,
    api_key: str | None = None,
) -> bytes:
    """Annotate a PDF and return the annotated PDF as bytes.

    Args:
        pdf_bytes: Raw bytes of the input PDF.
        filename:  Original filename (used to derive the document title).
        api_key:   Anthropic API key. Falls back to ANTHROPIC_API_KEY env var.

    Returns:
        Raw bytes of the annotated PDF with highlights, margin notes,
        symbols, underlines, and an executive summary cover page.
    """
    raise NotImplementedError(
        "The Ink annotation pipeline is proprietary and lives in a private repository. "
        "See the README for a description of how it works, or bring your own annotate_pdf() implementation."
    )

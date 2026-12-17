from pathlib import Path

import pymupdf
import re

def find_affiliation_marker_hints(page):
    """Find raised marker lists immediately after ordinary text."""
    hints = []
    superscript_flag = pymupdf.TEXT_FONT_SUPERSCRIPT

    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            for previous, current in zip(spans, spans[1:]):
                if previous["flags"] & superscript_flag:
                    continue
                if not current["flags"] & superscript_flag:
                    continue

                text = previous["text"].strip()
                marker = current["text"].strip()

                if text and text[-1].isalpha() and re.fullmatch(
                    r"[a-zA-Z0-9]+(?:\s*,\s*(?:[a-zA-Z]|[0-9]+))+",
                    marker,
                ):
                    hints.append({"text": text, "superscript": marker})

    return hints

def find_embedded_publication(document):
    """Return publication details that a publisher embedded in the PDF.

    Creation and modification dates are left out because they describe the
    file, and often postdate the paper.
    """
    details = []

    kind, reference = document.xref_get_key(-1, "Info")
    if kind == "xref":
        info = int(reference.split()[0])
        for key in ("Published", "Subject"):
            kind, value = document.xref_get_key(info, key)
            if kind == "string" and value.strip():
                details.append(f"{key}: {' '.join(value.split())}")

    for name, value in re.findall(
        r"<prism:(coverDate|coverDisplayDate|publicationDate)[^>]*>([^<]+)<",
        document.get_xml_metadata() or "",
    ):
        if value.strip():
            details.append(f"{name}: {' '.join(value.split())}")

    return details

def extract_pdf_information(pdf_path, pages_to_extract=3):
    """Extract metadata and text from the first pages of a PDF.

    Parameters
    ----------
    pdf_path : str or pathlib.Path
        Path to the PDF to inspect.
    pages_to_extract : int, optional
        Maximum number of pages to extract. Defaults to 3.

    Returns
    -------
    dict
        Filename, page count, embedded metadata and extracted page text.
    """

    pdf_path = Path(pdf_path)

    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if pages_to_extract < 1:
        raise ValueError("pages_to_extract must be at least 1")

    with pymupdf.open(pdf_path) as document:
        metadata = document.metadata or {}
        pages = []

        for page_index in range(min(pages_to_extract, len(document))):
            page = document[page_index]

            pages.append(
                {
                    "page_number": page_index + 1,
                    "text": page.get_text(),
                }
            )

        return {
            "filename": pdf_path.name,
            "page_count": len(document),
            "metadata": {
                "title": metadata.get("title", ""),
                "author": metadata.get("author", ""),
            },
            "embedded_publication": find_embedded_publication(document),
            "pages": pages,
            "affiliation_marker_hints": (
                find_affiliation_marker_hints(document[0]) if pages else []
            ),
        }

def ocr_first_page(pdf_path, *, tessdata_path):
    """Return English OCR text from the first page of a PDF."""
    from tesserocr import PSM, PyTessBaseAPI

    with pymupdf.open(pdf_path) as document:
        page = document[0].get_pixmap(
            dpi=300, colorspace=pymupdf.csGRAY, alpha=False
        )

    with PyTessBaseAPI(path=str(tessdata_path), lang="eng", psm=PSM.AUTO) as ocr:
        ocr.SetImageBytes(
            page.samples, page.width, page.height, page.n, page.stride
        )
        ocr.SetSourceResolution(300)
        return ocr.GetUTF8Text().strip()

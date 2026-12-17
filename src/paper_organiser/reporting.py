import os
import re
import tempfile
import unicodedata

from pathlib import Path
from jinja2 import Environment, PackageLoader, select_autoescape
from paper_organiser.extraction import extract_pdf_information
from paper_organiser.arxiv import extract_arxiv_stamp


def normalise_text(text):
    """Normalise text for a basic quotation comparison."""

    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip().casefold()


def check_evidence(evidence, source_text):
    """Compare each non-empty evidence line with the extracted PDF text.

    Returns the evidence lines that could not be found. This is a literal
    check after normalising whitespace, case and Unicode characters.
    """

    if not isinstance(evidence, str) or not evidence.strip():
        return ["No evidence provided."]

    source = normalise_text(source_text)
    unmatched = []

    for line in evidence.splitlines():
        line = line.strip()

        if line and normalise_text(line) not in source:
            unmatched.append(line)

    return unmatched


def create_review_table(
    results,
    pdf_directory,
    output_path=None,
    max_pages=3,
    overwrite=False,
):
    """Write an HTML table of proposals and evidence-check results.

    Parameters
    ----------
    results : list of dict
        Results returned by ``analyse_folder``.
    pdf_directory : str or pathlib.Path
        Folder containing the original PDFs.
    output_path : str or pathlib.Path
        Path for the HTML report.
    max_pages : int, optional
        Maximum number of pages to re-extract for checking evidence.

    Returns
    -------
    pathlib.Path
        Path to the generated report.
    """

    pdf_directory = Path(pdf_directory)

    if output_path is None:
        output_path = pdf_directory / "paper_organiser_review.html"
    else:
        output_path = Path(output_path)

    if not pdf_directory.is_dir():
        raise NotADirectoryError(f"Folder not found: {pdf_directory}")

    rows = []

    for item in results:
        filename = item["current_filename"]
        analysis = item.get("analysis") or {}
        verification = analysis.get("verification_response") or {}

        evidence = verification.get("evidence", "")
        uses_arxiv_year = item.get("year_source") == "arXiv original submission"
        if uses_arxiv_year:
            evidence = analysis.get("arxiv_stamp") or ""

        # These sources cannot be checked against the PDF's extracted text.
        external_source = {
            "first-page OCR": "Cited from first-page OCR",
            "Crossref": "From the Crossref record",
        }.get(analysis.get("verification_text_source"))
        if uses_arxiv_year or not evidence:
            external_source = None

        # Completed renames retain the original name in the record.
        # Read the PDF using its new name when checking its evidence.
        if item.get("status") == "Renamed":
            source_filename = item.get("proposed_filename", "")
        else:
            source_filename = filename

        if external_source:
            evidence_status = external_source
            evidence_detail = ""
        else:
            # The existing try/except goes here, indented one level.
            try:
                document = extract_pdf_information(
                    pdf_directory / source_filename,
                    pages_to_extract=max_pages,
                )

                source_text = "\n".join(
                    page["text"]
                    for page in document["pages"]
                )
                source_text += "\n" + "\n".join(document["embedded_publication"])

                if uses_arxiv_year and not evidence:
                    evidence = extract_arxiv_stamp(
                        document, analysis.get("arxiv_identifier")
                    ) or ""
                unmatched = check_evidence(evidence, source_text)

                if unmatched:
                    evidence_status = "Check evidence"
                    evidence_detail = "\n".join(unmatched)
                else:
                    evidence_status = "Evidence lines found"
                    evidence_detail = ""

            except Exception as error:
                evidence_status = "Could not check evidence"
                evidence_detail = str(error)

        proposal = item.get("proposed_filename")
        year_source = item.get("year_source")
        status = item.get("status") or "Needs review"

        if not proposal:
            rationale = f"No filename was proposed. Review status: {status}."
        elif uses_arxiv_year and status == "Year verification failed":
            rationale = (
                "Uses the year encoded in the arXiv identifier. "
                "Publication year verification failed, so this proposal needs review."
            )
        elif year_source:
            rationale = f"The year in the proposed filename comes from {year_source.lower()}."
        else:
            rationale = "The proposal has no recorded year source."

        for warning in verification.get("year_warnings") or []:
            rationale += f" {warning}."

        rows.append({
            "filename": filename,
            "proposal": proposal or "No proposal",
            "title": item.get("title") or "Untitled paper",
            "year_source": year_source or "Not established",
            "status": status,
            "rationale": rationale,
            "evidence": evidence,
            "evidence_status": evidence_status,
            "evidence_detail": evidence_detail,
        })

    environment = Environment(
        loader=PackageLoader("paper_organiser", "templates"),
        autoescape=select_autoescape(("html",)),
    )
    report = environment.get_template("review.html").render(rows=rows)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not overwrite:
        # Create a new report; fail if the path already exists.
        with output_path.open("x", encoding="utf-8") as file:
            file.write(report)

    else:
        # Write the new report first, then replace the old one.
        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output_path.parent,
                prefix=f".{output_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary_path = Path(file.name)
                file.write(report)

            os.replace(temporary_path, output_path)

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    return output_path
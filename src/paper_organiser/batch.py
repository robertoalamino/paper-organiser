import csv
import hashlib
import json
import os
import tempfile

from pathlib import Path

from paper_organiser.analysis import analyse_pdf
from paper_organiser.grobid import analyse_pdf_with_grobid, load_grobid
from paper_organiser.naming import (
    CONVENTIONAL_NAME,
    collect_used_orders,
    comparison_key,
    propose_filename,
    select_year,
)

def file_digest(path):
    """Return the SHA-256 digest of a file."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest()


def save_checkpoint(checkpoint_path, checkpoint):
    """Write a checkpoint using a temporary file and replace."""

    checkpoint_path = Path(checkpoint_path)
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=checkpoint_path.parent,
            prefix=f".{checkpoint_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(checkpoint, file, ensure_ascii=False, indent=2)

        os.replace(temporary_path, checkpoint_path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

def reconcile_renamed_results(directory, results):
    """Mark saved results as renamed when the log and file hash agree."""

    log_path = directory / "paper_organiser_rename_log.csv"

    if not log_path.is_file():
        return False

    with log_path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    logged_pairs = {
        (row["original_filename"], row["new_filename"])
        for row in rows
    }

    changed = False

    for item in results:
        original = item["current_filename"]
        proposed = item.get("proposed_filename", "")

        if not proposed or (original, proposed) not in logged_pairs:
            continue

        source = directory / original
        destination = directory / proposed

        # Reconcile only when the old name is gone and the new file
        # matches the content originally analysed.
        if (
            not source.exists()
            and destination.is_file()
            and not destination.is_symlink()
            and item.get("sha256")
            and file_digest(destination) == item["sha256"]
        ):
            if item.get("status") != "Renamed":
                item["status"] = "Renamed"
                changed = True

    return changed

def analyse_folder(
    directory,
    max_pages=3,
    model="qwen3:4b-instruct",
    timeout=120,
    checkpoint_path=None,
    retry_failed=False,
    reanalyse=None,
    ocr_tessdata_path=None,
    backend="ollama",
    online_lookup=False,
):
    """Analyse PDFs and return filename proposals.

    The backend is "ollama" or "grobid". GROBID ignores max_pages, model,
    and timeout, and saves to its own checkpoint file by default. With
    online_lookup, GROBID runs also check Crossref, which sends each
    paper's DOI, or its title and first author, over the internet.

    When checkpoint_path is supplied, results are saved after each paper.
    A later call with the same folder and settings resumes from that file.

    No PDFs are renamed.
    """

    directory = Path(directory).resolve()

    if backend not in {"ollama", "grobid"}:
        raise ValueError('backend must be "ollama" or "grobid"')

    if backend == "grobid" and ocr_tessdata_path is not None:
        raise ValueError("The OCR fallback is available only with Ollama.")

    if backend != "grobid" and online_lookup:
        raise ValueError("The online lookup is available only with GROBID.")

    if reanalyse is None:
        reanalyse = set()
    elif isinstance(reanalyse, (set, list, tuple)):
        reanalyse = set(reanalyse)
    else:
        raise TypeError(
            "reanalyse must be a set, list, or tuple of filenames"
        )

    if not all(
        isinstance(name, str) and name
        for name in reanalyse
    ):
        raise ValueError(
            "reanalyse must contain non-empty filenames"
        )

    if not directory.is_dir():
        raise NotADirectoryError(f"Folder not found: {directory}")

    ocr_options = {}
    if ocr_tessdata_path is not None:
        ocr_options["ocr_tessdata_path"] = ocr_tessdata_path

    settings = {
        "directory": str(directory),
        "max_pages": max_pages,
        "model": model,
        "timeout": timeout,
    }
    default_checkpoint = "paper_organiser_results.json"

    if backend == "grobid":
        settings = {
            "directory": str(directory),
            "backend": "grobid",
            "online_lookup": online_lookup,
        }
        default_checkpoint = (
            "paper_organiser_results_grobid_online.json"
            if online_lookup
            else "paper_organiser_results_grobid.json"
        )
        # Report a missing installation once, before analysing any paper.
        load_grobid()

    if checkpoint_path is None:
        checkpoint_path = directory / default_checkpoint
    else:
        checkpoint_path = Path(checkpoint_path)

    checkpoint = {
        "settings": settings,
        "results": [],
    }

    if checkpoint_path is not None and checkpoint_path.exists():
        with checkpoint_path.open(encoding="utf-8") as file:
            checkpoint = json.load(file)

        if checkpoint.get("settings") != settings:
            raise ValueError(
                "Checkpoint settings differ from this run. "
                "Use a different checkpoint file."
            )

        print(
            f"Loaded {len(checkpoint['results'])} saved result(s).",
            flush=True,
        )

    results = checkpoint["results"]

    if reconcile_renamed_results(directory, results):
        save_checkpoint(checkpoint_path, checkpoint)
        print("Updated completed renames in the checkpoint.")

    saved_by_name = {}

    for item in results:
        filename = item["current_filename"]

        if filename in saved_by_name:
            raise ValueError(f"Duplicate result in checkpoint: {filename}")

        saved_by_name[filename] = item

    pdf_files = sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() == ".pdf"
        ),
        key=lambda path: path.name.casefold(),
    )

    used_orders = collect_used_orders(directory)

    # Preserve order numbers already assigned by the checkpoint.
    for item in results:
        name = item.get("proposed_filename", "")
        match = CONVENTIONAL_NAME.fullmatch(name)

        if not match:
            continue

        surname, year, order, _read_marker = match.groups()

        key = (comparison_key(surname), year)
        used_orders.setdefault(key, set()).add(int(order))

    for pdf_path in pdf_files:
        if CONVENTIONAL_NAME.fullmatch(pdf_path.name):
            print(f"Skipping already named file: {pdf_path.name}")
            continue

        digest = file_digest(pdf_path)
        previous = saved_by_name.get(pdf_path.name)

        if previous is not None:
            if previous.get("sha256") != digest:
                raise ValueError(
                    f"PDF changed since the checkpoint: {pdf_path.name}. "
                    "Use a new checkpoint to analyse it again."
                )

            retryable = (
                previous.get("status") in {
                    "Initial analysis failed",
                    "Year verification failed",
                }
                or previous.get("status", "").startswith(
                    "PDF analysis failed:"
                )
            )

            if pdf_path.name in reanalyse:
                print(f"Reanalysing selected paper: {pdf_path.name}", flush=True)

            elif retry_failed and retryable:
                print(f"Retrying failed paper: {pdf_path.name}", flush=True)

            else:
                print(f"Using saved result: {pdf_path.name}", flush=True)
                continue

        print(f"Analysing: {pdf_path.name}", flush=True)

        item = {
            "current_filename": pdf_path.name,
            "sha256": digest,
            "proposed_filename": "",
            "title": "",
            "year_source": "Not established",
            "status": "Needs review",
            "analysis": None,
        }

        try:
            if backend == "grobid":
                analysis = analyse_pdf_with_grobid(
                    pdf_path, online_lookup=online_lookup
                )
            else:
                analysis = analyse_pdf(
                    pdf_path,
                    max_pages=max_pages,
                    model=model,
                    timeout=timeout,
                    **ocr_options,
                    verify_years=True,
                )

        except Exception as error:
            item["status"] = f"PDF analysis failed: {error}"

        else:
            item["analysis"] = analysis
            initial = analysis["initial_response"]
            verification = analysis["verification_response"]

            if initial is None:
                item["status"] = "Initial analysis failed"

            else:
                item["title"] = initial["title"].strip()

                if verification is None:
                    item["status"] = "Year verification failed"
                    arxiv_year = analysis.get("arxiv_submission_year")
                    if analysis.get("arxiv_stamp") and arxiv_year is not None:
                        try:
                            proposal = propose_filename(
                                initial["first_author"],
                                str(arxiv_year),
                                used_orders,
                            )
                        except ValueError:
                            pass
                        else:
                            item["proposed_filename"] = proposal
                            item["year_source"] = "arXiv original submission"
                else:
                    year, source = select_year(
                        verification,
                        arxiv_year=analysis.get("arxiv_submission_year"),
                    )
                    item["year_source"] = source

                    if not year:
                        item["status"] = "Publication year needs review"

                    else:
                        try:
                            item["proposed_filename"] = propose_filename(
                                initial["first_author"],
                                year,
                                used_orders,
                                read=pdf_path.stem.endswith("~"),
                            )

                        except ValueError as error:
                            item["status"] = (
                                f"Filename needs review: {error}"
                            )

                        else:
                            if source == "Working paper draft — check date":
                                item["status"] = (
                                    "Draft year — check evidence"
                                )
                            elif verification.get("year_warnings"):
                                item["status"] = "Year uncertain — check evidence"
                            else:
                                item["status"] = "Check evidence"

        # Preserve a previously successful result if reanalysis fails.
        previous_successful = (
            previous is not None
            and bool(previous.get("proposed_filename"))
            and previous.get("status") != "Initial analysis failed"
        )

        new_failed = (
            not item.get("proposed_filename")
            or item.get("status") in {
                "Initial analysis failed",
                "Year verification failed",
            }
            or item.get("status", "").startswith("PDF analysis failed:")
        )

        if previous_successful and new_failed:
            print(
                f"  Reanalysis failed; retaining previous result: "
                f"{pdf_path.name}",
                flush=True,
            )
        else:
            if previous is None:
                results.append(item)
            else:
                index = results.index(previous)
                results[index] = item

            saved_by_name[pdf_path.name] = item

        if checkpoint_path is not None:
            save_checkpoint(checkpoint_path, checkpoint)
            print("  Progress saved.", flush=True)

    return results
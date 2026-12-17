import argparse
from pathlib import Path

from paper_organiser import grobid
from paper_organiser.batch import analyse_folder
from paper_organiser.reporting import create_review_table


def main():
    parser = argparse.ArgumentParser(
        description="Generate a review report for a folder of academic PDFs."
    )
    parser.add_argument("pdf_directory", type=Path, help="Folder containing the PDFs")
    parser.add_argument(
        "--backend",
        choices=("ollama", "grobid"),
        default="ollama",
        help="Tool that reads the papers. GROBID is installed on first use.",
    )
    parser.add_argument(
        "--online-lookup",
        action="store_true",
        help="With GROBID, check years on Crossref. Sends each paper's DOI, "
        "or its title and first author, over the internet.",
    )
    args = parser.parse_args()

    if args.online_lookup and args.backend != "grobid":
        parser.error("--online-lookup requires --backend grobid")

    report_name = "paper_organiser_review.html"
    if args.backend == "grobid":
        report_name = (
            "paper_organiser_review_grobid_online.html"
            if args.online_lookup
            else "paper_organiser_review_grobid.html"
        )
        try:
            if not grobid.is_installed():
                grobid.setup()
            grobid.load_grobid()
        except RuntimeError as error:
            parser.exit(1, f"Error: {error}\n")

    results = analyse_folder(
        args.pdf_directory,
        max_pages=3,
        timeout=120,
        backend=args.backend,
        online_lookup=args.online_lookup,
    )

    report = create_review_table(
        results,
        pdf_directory=args.pdf_directory,
        output_path=args.pdf_directory / report_name,
        overwrite=True,
    )

    print(f"\nReview table: {report}")
    print("No PDFs were renamed.")


if __name__ == "__main__":
    main()
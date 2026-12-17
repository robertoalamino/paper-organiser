# Changelog

## Unreleased

- Added GROBID as an optional backend on macOS and Linux, selected with
  `--backend grobid` or `backend="grobid"`. It needs no Docker or server.
- Added an optional Crossref check for GROBID runs, selected with
  `--online-lookup` or `online_lookup=True`.
- Fixed arXiv identifiers being missed when the arXiv stamp comes after
  the first 15 lines of page one.

## 0.1.0

- Added local, Ollama-assisted bibliographic extraction for academic PDFs
  and filename proposals in the `FirstAuthor_Year_XX.pdf` format.
- Added source-linked publication-year evidence and an HTML report for
  reviewing proposals before approving any renames.
- Added resumable folder analysis and selective reanalysis.
- Added optional first-page OCR for publication-year verification.
- Added automated tests for Windows and Ubuntu with Python 3.15.

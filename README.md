# Paper Organiser

Paper Organiser is a Python library that proposes consistent filenames
for academic PDFs. Give it a folder of papers and it creates a review
report so you can check each proposal before renaming anything.

The library extracts text and metadata from each PDF and uses a local
Ollama model to identify the paper and its first author. A separate
verification pass asks the model to cite source lines for publication-year
claims. The library checks those references against the extracted text and
applies rules for choosing the year used in the filename.

On macOS and Linux you can use [GROBID](#use-grobid-instead-of-ollama)
instead of Ollama. It needs no language model, Docker, or server.

The folder workflow saves two files alongside your PDFs:

- `paper_organiser_review.html` shows the proposed filenames, the type
  of date used for each year, and the cited text for you to review.
- `paper_organiser_results.json` stores the analysis results so you can
  resume an interrupted run.

Open the HTML report in your browser to review the proposals. When
you're ready, you can preview the renames and apply them to the files
you explicitly approve.

## Naming Convention

Filenames follow:

```text
FirstAuthorSurname_Year_Order.pdf
```

For example:

```text
Ivanov_2020_01.pdf
Ivanov_2020_02.pdf
```

The final number distinguishes papers with the same first-author surname
and year. Paper Organiser processes PDFs in alphabetical order by their
original filenames, ignoring case, and assigns the lowest available
number for each surname and year. The number reflects processing order
and existing reservations. It carries no information about publication
chronology.

The suffix is padded to at least two digits, from `01` to `99`, and
continues with `100`, `101`, and so on when needed.

A `~` immediately before `.pdf` marks a paper as read:

```text
Ivanov_2020_01~.pdf
```

Existing filenames following the convention are skipped. Their order
numbers remain reserved.

## Quick start

These steps use Ollama. To use GROBID, follow steps 2 and 3, then go to
[Use GROBID instead of Ollama](#use-grobid-instead-of-ollama).

### 1. Install Python and Ollama

Install [Python 3.15 or later](https://www.python.org/downloads/) and
[Ollama](https://ollama.com/download), using the instructions for your
operating system. Ollama runs the language model used to read and
interpret the text extracted from your PDFs.

### 2. Download Paper Organiser

On the Paper Organiser GitHub page, click **Code → Download ZIP**.
Extract the ZIP and open the folder containing `README.md` and
`pyproject.toml`. This is the **Paper Organiser folder**. Your PDFs
can stay in a separate **papers folder**.

### 3. Open a terminal and install Paper Organiser

On **Windows**, open the Paper Organiser folder in File Explorer, type
`powershell` in the address bar, and press Enter. In the window that
opens, run these commands one at a time:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
```

On **macOS or Linux**, open Terminal and run the following. Replace
`/path/to/paper-organiser` with the path to the folder you extracted:

```bash
cd "/path/to/paper-organiser"
python3.15 -m venv .venv
./.venv/bin/python -m pip install .
```

These commands create a private Python environment for Paper Organiser
inside `.venv` and install the package there. The `.` at the end of
the install command means “install from the folder I am in”.

### 4. Start Ollama and download the model

Open Ollama if it is not already running. If you installed Ollama as a
command-line tool and its service is not running, enter `ollama serve`
in a separate terminal and leave it open.

In the terminal you used to install Paper Organiser, run:

```text
ollama pull qwen3:4b-instruct
```

This downloads the model used by the example. You only need to download
it once. Leave Ollama running while you use Paper Organiser.

### 5. Analyse your papers

For a first run, you can copy a few PDFs to a separate folder to see
how the workflow behaves. In the command below, replace the example
path with your papers folder. Keep the quotation marks, especially if
the path contains spaces.

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe examples\review_folder.py "C:\path\to\your papers"
```

**macOS or Linux (Terminal)**

```bash
./.venv/bin/python examples/review_folder.py "/path/to/your papers"
```

### 6. Open the review report

Open `paper_organiser_review.html` from your papers folder in a web
browser. It shows the proposed filenames, the source used to select
each year, and the cited text for review. Check the proposed author
and year against the paper before approving a rename.

Keep `paper_organiser_results.json` in the same folder. It saves
progress after each paper. If a run is interrupted, rerun the same
command to resume from that checkpoint.

This command leaves the original PDF filenames in place. To preview
or apply renames, open a Python script or notebook and follow
[Analyse a Folder](#analyse-a-folder) through the `analyse_folder()`
call, using the same papers folder. That call reuses the saved results.
Then follow [Review and Rename](#review-and-rename).

## Use GROBID instead of Ollama

[GROBID](https://github.com/grobidOrg/grobid) is a tool trained to read the
titles, authors, and dates of academic papers. It runs on macOS and Linux.
On Windows, use Ollama.

From the Paper Organiser folder, run:

```bash
./.venv/bin/python -m pip install ".[grobid]"
./.venv/bin/python examples/review_folder.py "/path/to/your papers" --backend grobid
```

The first run downloads Java 21 and GROBID and builds it, which takes
several minutes and needs about 4 GB of free disk space. The finished
installation is about 1.2 GB, in `.paper-organiser` in your home folder.
Later runs work offline and take about 20 seconds to load. To install it somewhere
else, set `PAPER_ORGANISER_GROBID_DIR` to a path without spaces.

GROBID saves `paper_organiser_results_grobid.json` and
`paper_organiser_review_grobid.html`, separate from the Ollama files, so
you can run both on the same folder and compare the reports.

In your own script, pass `backend="grobid"` to `analyse_folder()`. Run
`python -m paper_organiser.grobid` once first to install GROBID.

GROBID gives one date without saying whether it is a journal, online, or
draft date, so its year rules are simpler:

1. The original submission year for a paper with an arXiv stamp.
2. The date GROBID finds.
3. The year in a page-one publication line, such as a volume or copyright
   line.
4. The year the publisher embedded in the PDF.
5. The year in an arXiv identifier used as the filename.
6. A less certain page-one date, such as the dates of a conference.

The report marks a paper `Year uncertain — check evidence` when its dates
disagree or the year comes from step 6. Papers with no usable year get no
proposed filename. GROBID needs a text layer, so image-only scans fail, and
the OCR fallback works only with Ollama. See the
[test results](docs/experiments/2026-12-15-grobid.md) for accuracy.

### Check years online

Add `--online-lookup`, or pass `online_lookup=True` to `analyse_folder()`,
to check papers against [Crossref](https://www.crossref.org/). This is off
by default because it sends each paper's DOI over the internet, or its
title and first author when no DOI or year was found.

A record is used only if its title and first author match the paper. It
separates journal issue, online, and proceedings years, so the order in
[Year selection](#year-selection) applies. Years found by title are marked
uncertain, because they can belong to a reprint or a later version. These
runs save their own results and report, with `_online` in the filenames.

## Analyse a Folder

The [Quick start](#quick-start) uses a ready-made script. If you want to
analyse a folder from your own Python script or notebook, use the example
below. Replace the example path with the location of your PDFs. The code
analyses the folder and creates an HTML report of the proposed filenames
for you to review. It leaves the original filenames in place.

```python
from pathlib import Path

from paper_organiser.batch import analyse_folder
from paper_organiser.reporting import create_review_table

folder = Path(r"C:\path\to\your\papers")

results = analyse_folder(
    folder,
    max_pages=3,
    model="qwen3:4b-instruct",
    timeout=120,
)

report = create_review_table(
    results,
    pdf_directory=folder,
)

print("Review table:", report)
```

The first run creates these files in the PDF folder:

- `paper_organiser_results.json` — checkpoint and detailed model responses.
- `paper_organiser_review.html` — proposals and evidence checks.

Paper Organiser saves the results after analysing each paper. If a run
is interrupted, rerun the script with the same folder and settings to
resume. To retry papers whose analysis failed in a previous run, add
`retry_failed=True` to the `analyse_folder()` call and rerun the script.

To regenerate and overwrite an existing HTML report, replace the
`create_review_table()` call in the example with the following and
rerun the script.

```python
report = create_review_table(
    results,
    pdf_directory=folder,
    overwrite=True,
)
```

## Optional OCR fallback

Paper Organiser first tries to verify the publication year using the text
available in the PDF. If it cannot establish a usable year, you can enable
an extra check called optical character recognition (OCR). This reads
English text from an image of the first page and tries to verify the
year again. It can help with scanned PDFs whose text is missing or garbled.

### Enable OCR

From the Paper Organiser folder, install the OCR extra using the same
Python environment you set up in the Quick start.

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe -m pip install ".[ocr]"
```

**macOS or Linux (Terminal)**

```bash
./.venv/bin/python -m pip install ".[ocr]"
```

Download [`eng.traineddata`](https://github.com/tesseract-ocr/tessdata_fast/raw/refs/heads/main/eng.traineddata).
This is the English language data file the OCR engine uses to recognise
text. Save it in a folder of your choice, such as `tessdata`.

In your Python script or notebook, add `ocr_tessdata_path` to the
`analyse_folder()` call. Give it the path to the **folder containing**
`eng.traineddata`.

```python
results = analyse_folder(
    folder,
    max_pages=3,
    model="qwen3:4b-instruct",
    timeout=120,
    ocr_tessdata_path=Path("/path/to/tessdata"),
)
```

To retry saved analysis or verification failures with OCR enabled, add
`retry_failed=True` to the `analyse_folder()` call. For a paper marked
`Publication year needs review`, pass its current filename explicitly,
for example `reanalyse=["paper.pdf"]`.

## Review and Rename

Open the HTML report and check the proposed filenames against the papers.
For each proposal, review the first author, year, and cited evidence.
The evidence check confirms that the quoted text appears in the extracted
PDF text. You still need to judge whether it supports the proposed year.

### Preview the Renames

In the same Python script or notebook where you ran `analyse_folder()`,
list only the PDFs you want to **leave unchanged**. Use their current
filenames, including `.pdf`, as shown in the report. If every proposal
looks right, use `leave_unchanged = set()`.

The preview includes every proposal from the reviewed results except
the files you listed. Papers without a proposed filename are skipped
automatically.

```python
from paper_organiser.renaming import rename_approved

leave_unchanged = {
    "first incorrect paper.pdf",
    "second incorrect paper.pdf",
}

candidates = [
    item["current_filename"]
    for item in results
    if item.get("proposed_filename")
]

unknown = leave_unchanged.difference(candidates)
if unknown:
    raise ValueError(f"No rename proposal for: {', '.join(sorted(unknown))}")

approved = [name for name in candidates if name not in leave_unchanged]

preview = rename_approved(folder, results, approved_filenames=approved)
print(f"{len(preview)} proposed renames")
for original, proposed in preview:
    print(f"{original} -> {proposed}")
```

If the preview includes a file you want to keep as it is, add its current
filename to `leave_unchanged` and run the preview again.

### Apply the renames

Once the preview shows exactly the changes you want, run the following
with the same `folder`, `results`, and `approved` list used for that preview.
If you analyse the folder again and the proposals change, review a fresh
preview before applying them.

```python
rename_approved(
    folder,
    results,
    approved_filenames=approved,
    apply=True,
)
```

Before renaming, Paper Organiser checks that the source PDFs still match
the files it analysed and that the destination filenames are available.
It records completed renames in `paper_organiser_rename_log.csv` in the
PDF folder.

## Year selection

With Ollama, after verification, Paper Organiser uses the first applicable year in
this order:

1. The journal issue year.
2. The online publication year.
3. The proceedings year for a document classified as a conference paper.
4. The draft year for a document classified as a working paper, flagged
   for review.
5. The original submission year encoded in the arXiv identifier for a
   document classified as an arXiv preprint.

If verification fails, Paper Organiser can still propose a filename for
review when it has identified an arXiv submission year and found a
matching arXiv stamp in the PDF. The result retains the status
`Year verification failed`.

If the cited evidence does not support the proposed year or you are
unsure about it, add the paper’s current filename to `leave_unchanged`
when following [Review and Rename](#review-and-rename).

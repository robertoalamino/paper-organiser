"""Optional GROBID backend. It runs inside Python, without Docker or a server.

Run ``python -m paper_organiser.grobid`` to download and build GROBID.
"""

import functools
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ElementTree

from pathlib import Path
from urllib.request import urlopen

from paper_organiser.arxiv import (
    arxiv_submission_year,
    extract_arxiv_identifier,
    extract_arxiv_stamp,
)
from paper_organiser.crossref import DOI, find_doi, look_up
from paper_organiser.extraction import extract_pdf_information
from paper_organiser.naming import comparison_key, select_year


GROBID_VERSION = "0.9.1"
SOURCE_URL = (
    "https://github.com/grobidOrg/grobid/archive/refs/tags/"
    f"{GROBID_VERSION}.tar.gz"
)
INSTALL_EXTRA = 'python -m pip install ".[grobid]"'
SETUP_COMMAND = "python -m paper_organiser.grobid"

TEI = {"tei": "http://www.tei-c.org/ns/1.0"}

# GROBID's own configuration writes a logs folder to the current directory.
LOGGING_CONFIGURATION = """<configuration>
  <appender name="STDERR" class="ch.qos.logback.core.ConsoleAppender">
    <target>System.err</target>
    <encoder><pattern>%level %logger{0} - %msg%n</pattern></encoder>
  </appender>
  <root level="ERROR"><appender-ref ref="STDERR"/></root>
</configuration>
"""

# Page-one lines that usually date the publication itself.
DATED_LINE = re.compile(
    r"\bvol(?:ume)?\b|\bpp\.|\bissue\b|\bconference on\b|\bcopyright\b|©|c⃝"
    r"|^(?:journal|proceedings|transactions)\b"
    r"|^(?:first )?published\b",
    re.IGNORECASE,
)

EMBEDDED_VENUE = re.compile(
    r"\b(?:proceedings|conference|symposium|workshop|journal|transactions)\b"
    r"|\((?:19|20)\d{2}\)",
    re.IGNORECASE,
)

MONTH_AND_YEAR = re.compile(
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?"
    r"(?:\s+\d{1,2},?)?\s+(?:19|20)\d{2}",
    re.IGNORECASE,
)

# Looser patterns, searched in text joined across lines. They can match the
# date of another event, so a year found this way always carries a warning.
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
LOOSE_DATES = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\bvol\b.{{0,40}}{MONTH},?\s+(?P<year>(?:19|20)\d{{2}})\b",
        r"\bcopy-?\s?right\s+(?P<year>(?:19|20)\d{2})\b",
        r"\b(?P<year>(?:19|20)\d{2}) Association for\b",
        rf"\b{MONTH}\s+\d{{1,2}}\s?[-–]\s?\d{{1,2}},?\s+(?P<year>(?:19|20)\d{{2}})\b",
        r"\((?-i:[A-Z]{3,})\),?\s+(?P<year>(?:19|20)\d{2})\b",
    )
]

# Older journals print a line such as "By A. M. TURING."
BYLINE = re.compile(
    r"(?:By|BY|by)\s+((?:[A-Z][\w'’-]*\.?\s+){1,4}[A-Z][\w'’-]+)\.?"
)


def install_directory():
    """Return the folder that holds GROBID, its models, and Java."""
    configured = os.environ.get("PAPER_ORGANISER_GROBID_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path.home() / ".paper-organiser" / f"grobid-{GROBID_VERSION}"


def is_installed():
    """Check whether setup has completed."""
    # Setup moves the finished folder into place as its last step.
    return (install_directory() / "grobid-core.jar").is_file()


def _check_requirements():
    if platform.system() not in {"Darwin", "Linux"}:
        raise RuntimeError(
            "GROBID supports only macOS and Linux. Use the Ollama backend instead."
        )

    try:
        import jdk  # noqa: F401
        import jpype  # noqa: F401
    except ImportError as error:
        raise RuntimeError(
            f"The GROBID packages are missing. Run: {INSTALL_EXTRA}"
        ) from error

    if re.search(r"\s", str(install_directory())):
        raise RuntimeError(
            f"GROBID cannot run from a path with spaces: {install_directory()}. "
            "Set PAPER_ORGANISER_GROBID_DIR to a folder without spaces."
        )


def _find_one(directory, pattern):
    match = next(iter(sorted(directory.rglob(pattern))), None)
    if match is None:
        raise RuntimeError(f"Could not find {pattern} in {directory}")
    return match


def setup():
    """Download and build GROBID with a private copy of Java 21."""
    _check_requirements()
    destination = install_directory()

    if is_installed():
        print(f"GROBID is already installed in {destination}", flush=True)
        return destination

    if destination.exists():
        raise RuntimeError(
            f"{destination} exists but has no working GROBID. "
            "Move or delete it, then run setup again."
        )

    import jdk

    destination.parent.mkdir(parents=True, exist_ok=True)

    # Build beside the destination so an interrupted setup leaves no install.
    with tempfile.TemporaryDirectory(
        prefix=".grobid-setup-", dir=destination.parent
    ) as temporary:
        work = Path(temporary)
        finished = work / "finished"
        finished.mkdir()

        print("GROBID setup 1/3: downloading Java 21", flush=True)
        (finished / "jdk").mkdir()
        jdk.install("21", path=str(finished / "jdk"))
        java_home = _find_one(finished / "jdk", "bin/javac").parent.parent

        print("GROBID setup 2/3: downloading GROBID (about 375 MB)", flush=True)
        archive = work / "grobid.tar.gz"
        with urlopen(SOURCE_URL, timeout=60) as response, archive.open("wb") as file:
            shutil.copyfileobj(response, file)
        with tarfile.open(archive) as source:
            source.extractall(work, filter="data")
        archive.unlink()

        print("GROBID setup 3/3: building GROBID", flush=True)
        source_directory = work / f"grobid-{GROBID_VERSION}"
        build = subprocess.run(
            ["./gradlew", "--no-daemon", "-q", ":grobid-core:shadowJar", "-x", "test"],
            cwd=source_directory,
            env={
                **os.environ,
                "JAVA_HOME": str(java_home),
                "GRADLE_USER_HOME": str(work / "gradle"),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if build.returncode != 0:
            raise RuntimeError(f"The GROBID build failed:\n{build.stdout[-3000:]}")

        jar = _find_one(source_directory / "grobid-core" / "build" / "libs", "*onejar.jar")
        shutil.move(jar, finished / "grobid-core.jar")
        shutil.move(source_directory / "grobid-home", finished / "grobid-home")
        (finished / "logback.xml").write_text(LOGGING_CONFIGURATION, encoding="utf-8")
        finished.rename(destination)

    print(f"GROBID is ready in {destination}", flush=True)
    return destination


@functools.cache
def load_grobid():
    """Start GROBID in this process and return a PDF-to-TEI-header function."""
    _check_requirements()
    directory = install_directory()
    if not is_installed():
        raise RuntimeError(f"GROBID is not installed. Run: {SETUP_COMMAND}")

    import jpype

    if jpype.isJVMStarted():
        raise RuntimeError("Java is already running in this process without GROBID.")

    jpype.startJVM(
        str(_find_one(directory / "jdk", "lib/server/libjvm.*")),
        "--enable-native-access=ALL-UNNAMED",
        f"-Dlogback.configurationFile={directory / 'logback.xml'}",
        classpath=[str(directory / "grobid-core.jar")],
        convertStrings=True,
    )

    finder = jpype.JClass("org.grobid.core.main.GrobidHomeFinder")
    properties = jpype.JClass("org.grobid.core.utilities.GrobidProperties")
    factory = jpype.JClass("org.grobid.core.factory.GrobidFactory")
    bibliographic_item = jpype.JClass("org.grobid.core.data.BiblioItem")

    locations = jpype.java.util.Arrays.asList(str(directory / "grobid-home"))
    properties.getInstance(finder(locations))
    engine = factory.getInstance().createEngine()

    def process_header(pdf_path):
        # The default settings make no online lookups.
        return str(engine.processHeader(str(pdf_path), bibliographic_item()))

    return process_header


def _text(element):
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def parse_header(tei):
    """Read the title, first author, and publication date from a TEI header."""
    # GROBID never emits a DOCTYPE. Refusing one rules out entity expansion.
    if "<!DOCTYPE" in tei:
        raise ValueError("Unexpected DOCTYPE in GROBID output")

    root = ElementTree.fromstring(tei)

    authors = []
    for name in root.iterfind(
        ".//tei:sourceDesc/tei:biblStruct/tei:analytic/tei:author/tei:persName", TEI
    ):
        surname = _text(name.find("tei:surname", TEI))
        if surname:
            forenames = [_text(part) for part in name.iterfind("tei:forename", TEI)]
            authors.append(" ".join([*forenames, surname]))

    date = root.find(".//tei:publicationStmt/tei:date", TEI)
    if date is None:
        date = root.find(".//tei:sourceDesc//tei:imprint/tei:date", TEI)
    year = re.match(r"\d{4}", date.get("when", "")) if date is not None else None

    return {
        "title": _text(root.find(".//tei:titleStmt/tei:title", TEI)),
        "authors": authors,
        "year": year.group() if year else "",
        "date_text": _text(date),
    }


def find_labelled_year(lines, title="", first_author=""):
    """Return the year and text of the first line that dates the publication."""
    # A paper's own citation names its author and the start of its title.
    surname = comparison_key(first_author).split()[-1:]
    citation_words = [*surname, *comparison_key(title).split()[:2]]

    for line in lines:
        years = set(re.findall(r"\b(?:19|20)\d{2}\b", line))
        if len(years) != 1:
            continue
        key = comparison_key(line)
        cites_itself = len(citation_words) == 3 and all(
            re.search(rf"\b{re.escape(word)}(?!\w)", key) for word in citation_words
        )
        if cites_itself or DATED_LINE.search(line) or MONTH_AND_YEAR.fullmatch(line):
            return years.pop(), line
    return "", ""


def find_loose_year(lines):
    """Return the year and text of a less certain date on page one."""
    text = " ".join(lines)
    for pattern in LOOSE_DATES:
        match = pattern.search(text)
        if match:
            return match.group("year"), match.group()
    return "", ""


def find_running_year(page_lines):
    """Return a year printed alone on both of the first two pages."""
    if len(page_lines) < 2:
        return ""
    alone = [
        {line for line in lines if re.fullmatch(r"(?:19|20)\d{2}", line)}
        for lines in page_lines[:2]
    ]
    shared = alone[0] & alone[1]
    return shared.pop() if len(shared) == 1 else ""


def find_embedded_year(details):
    """Return the year and text of embedded details that date the publication."""
    for detail in details:
        # A DOI can contain digits that look like a year.
        text = DOI.sub("", detail)
        years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text))
        if len(years) == 1 and (
            not detail.startswith("Subject:") or EMBEDDED_VENUE.search(text)
        ):
            return years.pop(), detail
    return "", ""


def is_editor(name, lines):
    """Check whether page one labels a name as an editor of the journal."""
    surname = comparison_key(name).split()[-1]
    return any(
        surname in comparison_key(line)
        and any(
            re.fullmatch(r"(?:associate |guest )?editors?", later, re.IGNORECASE)
            for later in lines[index + 1 : index + 3]
        )
        for index, line in enumerate(lines)
    )


def find_author(document, lines):
    """Find a first author that GROBID missed, or return an empty string."""
    for line in lines[:15]:
        match = BYLINE.fullmatch(line)
        if match:
            return match.group(1)

    # Embedded authors can be wrong, so require the name on page one.
    author = re.split(r"[,;&]|\band\b", document["metadata"].get("author", ""))[0]
    author = " ".join(author.split())
    page = comparison_key(" ".join(lines))
    if " " in author and comparison_key(author) in page:
        return author
    return ""


def analyse_pdf_with_grobid(pdf_path, process_header=None, online_lookup=False):
    """Analyse a PDF and return the same structure as ``analyse_pdf``.

    A stamped arXiv preprint uses the year in its identifier, because GROBID
    tends to return the revision date. Other papers use GROBID's date, then a
    page-one line that dates the publication, then embedded details. Years
    that disagree with the chosen one are recorded as warnings.

    With online_lookup, a matching Crossref record takes priority.
    """
    if process_header is None:
        process_header = load_grobid()

    header = parse_header(process_header(pdf_path))
    document = extract_pdf_information(pdf_path, pages_to_extract=2)
    identifier = extract_arxiv_identifier(document)
    stamp = extract_arxiv_stamp(document, identifier)
    page_lines = [
        [line.strip() for line in page["text"].splitlines() if line.strip()]
        for page in document["pages"]
    ]
    lines = page_lines[0] if page_lines else []

    title = header["title"]
    if not title:
        embedded_title = " ".join(document["metadata"].get("title", "").split())
        if comparison_key(embedded_title) in comparison_key(" ".join(lines)):
            title = embedded_title
    first_author = next(
        (name for name in header["authors"] if not is_editor(name, lines)), ""
    ) or find_author(document, lines)

    warnings = []
    verification = {"document_type": "", "publication_year": "", "evidence": ""}
    labelled_year, labelled_line = find_labelled_year(lines, title, first_author)
    if not labelled_year:
        labelled_year = labelled_line = find_running_year(page_lines)
    embedded = document.get("embedded_publication", [])
    embedded_year, embedded_detail = find_embedded_year(embedded)

    if stamp:
        verification["document_type"] = "arXiv preprint"
        verification["evidence"] = stamp
    elif header["year"]:
        # Show the whole source line when the date can be found in one.
        date_text = header["date_text"]
        verification["publication_year"] = header["year"]
        verification["evidence"] = next(
            (line for line in lines if date_text and date_text in line), date_text
        )
    elif labelled_year:
        verification["publication_year"] = labelled_year
        verification["evidence"] = labelled_line
    elif embedded_year:
        verification["publication_year"] = embedded_year
        verification["evidence"] = embedded_detail
    elif identifier:
        verification["document_type"] = "arXiv preprint"
    else:
        loose_year, loose_text = find_loose_year(lines)
        if loose_year:
            verification["publication_year"] = loose_year
            verification["evidence"] = loose_text
            warnings.append(
                "The date may belong to another event mentioned on page one"
            )

    arxiv_year = arxiv_submission_year(identifier)
    text_source = "PDF"
    attempts = []

    if online_lookup:
        doi = find_doi("\n".join([*embedded, *lines]))
        offline_year, _ = select_year(verification, arxiv_year=arxiv_year)
        try:
            # Searching by title is less certain, so use it only when needed.
            record = (
                look_up(title, first_author, doi)
                if doi or not offline_year
                else None
            )
        except (OSError, ValueError, KeyError) as error:
            attempts.append(f"Crossref lookup failed: {error!r}")
            record = None
        if record and select_year(record)[0]:
            verification = record
            text_source = "Crossref"
            warnings = record.pop("warnings")

    # A stamped preprint's GROBID date is a revision date, so leave it out.
    year, _ = select_year(verification, arxiv_year=arxiv_year)
    others = [(labelled_year, labelled_line), (embedded_year, embedded_detail)]
    if not stamp:
        others.append((header["year"], header["date_text"]))
    warnings.extend(
        f"Another date was found: {text}"
        for other, text in others
        if year and other and other != year
    )
    verification["year_warnings"] = warnings

    return {
        "filename": document["filename"],
        "backend": f"GROBID {GROBID_VERSION}",
        "grobid_header": header,
        "initial_response": (
            {"title": title, "first_author": first_author}
            if first_author
            else None
        ),
        "verification_response": verification,
        "verification_text_source": text_source,
        "verification_attempts": attempts,
        "arxiv_identifier": identifier,
        "arxiv_submission_year": arxiv_year,
        "arxiv_stamp": stamp,
    }


if __name__ == "__main__":
    try:
        setup()
    except RuntimeError as error:
        raise SystemExit(f"Error: {error}") from None


"""Deterministic extraction of years from arXiv identifiers."""

import re


MODERN_ID = re.compile(
    r"^(?P<year>\d{2})(?P<month>\d{2})\."
    r"(?P<number>\d{4,5})(?:v[1-9]\d*)?$"
)

LEGACY_ID = re.compile(
    r"^[a-z][a-z.-]*/(?P<year>\d{2})(?P<month>\d{2})"
    r"(?P<number>\d{3})(?:v[1-9]\d*)?$",
    re.IGNORECASE,
)


def arxiv_submission_year(identifier):
    """Return the original arXiv submission year, or None.

    Supports modern and legacy identifiers, with optional
    version suffixes. Does not use the revision date.
    """

    if not isinstance(identifier, str):
        return None

    identifier = identifier.strip()
    match = MODERN_ID.fullmatch(identifier)

    if match:
        year = int(match.group("year"))
        month = int(match.group("month"))
        number = match.group("number")

        full_year = 2000 + year

        if not 1 <= month <= 12:
            return None

        # Five-digit sequence numbers began in January 2015.
        if full_year < 2015 and len(number) != 4:
            return None

        if full_year >= 2015 and len(number) != 5:
            return None

        if full_year < 2007 or (full_year == 2007 and month < 4):
            return None

        return full_year

    match = LEGACY_ID.fullmatch(identifier)

    if match:
        year = int(match.group("year"))
        month = int(match.group("month"))

        if not 1 <= month <= 12:
            return None

        full_year = 1900 + year if year >= 91 else 2000 + year

        if full_year < 1991:
            return None

        if full_year > 2007 or (
            full_year == 2007 and month > 3
        ):
            return None

        return full_year

    return None


# Match modern and legacy identifiers embedded in text.
ARXIV_REFERENCE = re.compile(
    r"(?<![A-Za-z0-9/])"
    r"(?:arXiv\s*:\s*)?"
    r"("
    r"\d{4}\.\d{4,5}"
    r"|"
    r"[a-z][a-z.-]*/\d{7}"
    r")"
    r"(?:v[1-9]\d*)?"
    r"(?![A-Za-z0-9]|\.(?!pdf\b))",
    re.IGNORECASE,
)


def _identifiers_in_text(text):
    """Find valid arXiv identifiers in a string."""

    if not isinstance(text, str):
        return set()

    identifiers = set()

    for match in ARXIV_REFERENCE.finditer(text):
        candidate = match.group(0).strip()

        # Remove the optional arXiv prefix.
        candidate = re.sub(
            r"^arXiv\s*:\s*",
            "",
            candidate,
            flags=re.IGNORECASE,
        )

        # Remove the version suffix for comparison.
        candidate = re.sub(
            r"v[1-9]\d*$",
            "",
            candidate,
            flags=re.IGNORECASE,
        )

        if arxiv_submission_year(candidate) is not None:
            identifiers.add(candidate.lower())

    return identifiers

def _find_stamps(document):
    """Return (line, identifier) pairs for dated arXiv stamps on page one."""

    pages = document.get("pages", [])
    if not pages:
        return []

    stamps = []
    for line in pages[0].get("text", "").splitlines():
        stamp = re.fullmatch(
            r"arXiv\s*:\s*(?P<identifier>\S+)"
            r"(?:\s+\[[^\]\r\n]+\])?"
            r"\s+\d{1,2}\s+[A-Za-z]{3}\s+\d{4}",
            line.strip(),
            flags=re.IGNORECASE,
        )
        if stamp:
            stamps.extend(
                (line, identifier)
                for identifier in _identifiers_in_text(stamp.group("identifier"))
            )

    return stamps

def extract_arxiv_stamp(document, identifier):
    """Return a matching dated arXiv stamp from the first page, or None."""

    for line, stamped_identifier in _find_stamps(document):
        if stamped_identifier == identifier:
            return line

    return None

def extract_arxiv_identifier(document):
    """Find an arXiv identifier using conservative evidence.

    Search the first 15 non-empty lines of page one, dated arXiv
    stamps anywhere on page one, and embedded metadata. Use the
    filename as a fallback only when its stem is itself a valid
    arXiv identifier.

    Return None when evidence is conflicting or insufficient.
    """

    pages = document.get("pages", [])
    metadata = document.get("metadata") or {}

    header_text = ""
    if pages:
        first_page = pages[0].get("text", "")
        header_lines = [
            line.strip()
            for line in first_page.splitlines()
            if line.strip()
        ]
        header_text = "\n".join(header_lines[:15])

    header_ids = _identifiers_in_text(header_text)

    # The vertical stamp is often the last text extracted from the page.
    header_ids.update(identifier for _, identifier in _find_stamps(document))

    metadata_ids = set()
    for field in ("title", "author"):
        metadata_ids.update(
            _identifiers_in_text(metadata.get(field, ""))
        )

    filename = document.get("filename", "")
    filename_stem = re.sub(
        r"\.pdf$",
        "",
        filename,
        flags=re.IGNORECASE,
    )

    filename_id = None
    if arxiv_submission_year(filename_stem) is not None:
        filename_id = re.sub(
            r"v[1-9]\d*$",
            "",
            filename_stem,
            flags=re.IGNORECASE,
        ).lower()

    # Conflicting evidence must not be resolved by guessing.
    candidates = header_ids | metadata_ids
    if filename_id is not None:
        candidates.add(filename_id)

    if len(candidates) != 1:
        return None

    return next(iter(candidates))

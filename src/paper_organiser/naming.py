import re
import unicodedata
from pathlib import Path


CONVENTIONAL_NAME = re.compile(
    r"^(.+)_(\d{4})_(\d{2,})(~?)\.pdf$",
    re.IGNORECASE,
)


def comparison_key(text):
    """Make names comparable without case or accent differences."""

    normalised = unicodedata.normalize("NFKD", text)

    return "".join(
        character
        for character in normalised
        if not unicodedata.combining(character)
    ).casefold()


def select_year(verification, arxiv_year=None):
    """Select a year and describe the evidence used."""

    for field, source in (
        ("journal_issue_year", "Journal issue"),
        ("online_publication_year", "Online publication"),
    ):
        year = verification.get(field, "")

        if isinstance(year, str) and re.fullmatch(r"\d{4}", year.strip()):
            return year.strip(), source

    document_type = verification.get("document_type")
    if (
        isinstance(document_type, str)
        and document_type.strip().casefold() == "conference paper"
    ):
        year = verification.get("conference_proceedings_year", "")
        if isinstance(year, str) and re.fullmatch(r"\d{4}", year.strip()):
            return year.strip(), "Conference proceedings"

    document_type = verification.get("document_type", "")
    draft_year = verification.get("draft_year", "")

    if (
        isinstance(document_type, str)
        and document_type.strip().casefold() == "working paper"
        and isinstance(draft_year, str)
        and re.fullmatch(r"\d{4}", draft_year.strip())
    ):
        return draft_year.strip(), "Working paper draft — check date"

    if (
        isinstance(document_type, str)
        and document_type.strip().casefold() == "arxiv preprint"
        and isinstance(arxiv_year, int)
        and not isinstance(arxiv_year, bool)
        and 1991 <= arxiv_year <= 2099
    ):
        return str(arxiv_year), "arXiv original submission"

    # GROBID reports one date without saying which kind it is.
    year = verification.get("publication_year", "")
    if isinstance(year, str) and re.fullmatch(r"\d{4}", year.strip()):
        return year.strip(), "Publication date (type not identified)"

    return "", "Not established"


def collect_used_orders(directory):
    """Collect order numbers from filenames already in a folder."""

    directory = Path(directory)
    used_orders = {}

    for path in directory.iterdir():
        if not path.is_file():
            continue

        match = CONVENTIONAL_NAME.fullmatch(path.name)

        if not match:
            continue

        surname, year, order, _read_marker = match.groups()
        key = (comparison_key(surname), year)

        used_orders.setdefault(key, set()).add(int(order))

    return used_orders


def propose_filename(first_author, year, used_orders, read=False):
    """Propose a filename and reserve its order number.

    Parameters
    ----------
    first_author : str
        Full name of the first author.
    year : str
        Four-digit year selected for the filename.
    used_orders : dict
        Existing and previously reserved order numbers. This dictionary
        is updated so later proposals in the same batch remain distinct.
    read : bool, optional
        Whether to add the ``~`` read marker before the extension.
    """

    if not isinstance(first_author, str) or not first_author.strip():
        raise ValueError("A first-author name is required")

    if not isinstance(year, str) or not re.fullmatch(r"\d{4}", year):
        raise ValueError("Year must be a four-digit string")

    # Follow the agreed rule: use the author's final name.
    surname = first_author.strip().split()[-1]

    # Make all-uppercase names readable while retaining mixed-case names.
    if surname.isupper():
        surname = surname.title()

    if (
        surname in {".", ".."}
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', surname)
        or surname.endswith((".", " "))
    ):
        raise ValueError(f"Invalid surname for a filename: {surname!r}")

    key = (comparison_key(surname), year)
    numbers = used_orders.setdefault(key, set())

    order = 1

    while order in numbers:
        order += 1

    numbers.add(order)

    marker = "~" if read else ""

    return f"{surname}_{year}_{order:02d}{marker}.pdf"
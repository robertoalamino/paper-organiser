"""Optional Crossref lookup. It sends a DOI, or a title and author, online."""

import json
import re

from difflib import SequenceMatcher
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from paper_organiser.naming import comparison_key


API_URL = "https://api.crossref.org/works"
DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>|]+", re.IGNORECASE)


def find_doi(text):
    """Return the first DOI in some text, or None."""
    match = DOI.search(text)
    return match.group().rstrip(".,;:)]}") if match else None


def _get(url, timeout):
    with urlopen(url, timeout=timeout) as response:
        return json.load(response)["message"]


def _words(text):
    return " ".join(re.findall(r"\w+", comparison_key(text)))


def _matches(record, title, first_author):
    """Check that a record describes this paper and not one that it cites."""
    record_title = _words(" ".join(record.get("title") or []))
    surname = _words((record.get("author") or [{}])[0].get("family", ""))
    if not record_title or not surname:
        return False

    similarity = SequenceMatcher(None, record_title, _words(title)).ratio()
    author_words = f" {_words(first_author)} "
    return similarity >= 0.9 and f" {surname} " in author_words


def _year(record, field):
    parts = (record.get(field) or {}).get("date-parts") or [[None]]
    return str(parts[0][0]) if parts[0] and parts[0][0] else ""


def look_up(title, first_author, doi=None, timeout=30):
    """Return publication-year fields for ``select_year``, or None.

    The record must match the title and first author read from the PDF. A
    title can match reprints and later versions, so a search without a DOI
    uses the earliest record and adds a warning.
    """
    if not title or not first_author:
        return None

    if doi:
        records = [_get(f"{API_URL}/{quote(doi, safe='/')}", timeout)]
    else:
        query = urlencode(
            {"query.bibliographic": f"{title} {first_author}", "rows": 10}
        )
        records = _get(f"{API_URL}?{query}", timeout)["items"]

    matches = []
    for record in records:
        kind = record.get("type")
        if kind not in {"journal-article", "proceedings-article"}:
            continue
        if not _matches(record, title, first_author):
            continue

        fields = {"document_type": "", "publication_year": ""}
        if kind == "journal-article":
            fields["document_type"] = "journal article"
            fields["journal_issue_year"] = _year(record, "published-print")
            fields["online_publication_year"] = _year(record, "published-online")
            dates = (
                f"issue {fields['journal_issue_year'] or 'not given'}, "
                f"online {fields['online_publication_year'] or 'not given'}"
            )
        else:
            fields["document_type"] = "conference paper"
            fields["conference_proceedings_year"] = _year(record, "issued")
            dates = f"proceedings {fields['conference_proceedings_year']}"

        fields["evidence"] = f"Crossref {record.get('DOI', '')}: {dates}"
        year = _year(record, "issued")
        if year:
            matches.append((year, fields))

    if not matches:
        return None

    matches.sort(key=lambda match: match[0])
    _, fields = matches[0]
    fields["warnings"] = []
    if not doi:
        years = ", ".join(sorted({year for year, _ in matches}))
        fields["warnings"].append(
            "The year came from a title search, which can match another "
            f"version of the paper. Years found: {years}"
        )
    return fields

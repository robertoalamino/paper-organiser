
"""Unit tests for arXiv identifier parsing."""

import unittest

from paper_organiser.arxiv import (
    arxiv_submission_year,
    extract_arxiv_identifier,
    extract_arxiv_stamp,
)


class TestArxivSubmissionYear(unittest.TestCase):

    def test_modern_identifier(self):
        self.assertEqual(
            arxiv_submission_year("1104.2066"),
            2011,
        )

    def test_revision_does_not_change_year(self):
        self.assertEqual(
            arxiv_submission_year("1104.2066v3"),
            2011,
        )

    def test_recent_identifier(self):
        self.assertEqual(
            arxiv_submission_year("2504.12345v2"),
            2025,
        )

    def test_legacy_identifier(self):
        self.assertEqual(
            arxiv_submission_year("quant-ph/9701001v4"),
            1997,
        )

    def test_invalid_month(self):
        self.assertIsNone(
            arxiv_submission_year("1113.2066"),
        )

    def test_invalid_identifier(self):
        self.assertIsNone(
            arxiv_submission_year("not-an-arxiv-id"),
        )

    def test_invalid_sequence_length(self):
        self.assertIsNone(
            arxiv_submission_year("1104.12345"),
        )

    def test_invalid_input_type(self):
        self.assertIsNone(
            arxiv_submission_year(None),
        )


    def test_extract_from_first_page(self):
        document = {
            "filename": "paper.pdf",
            "metadata": {"title": "", "author": ""},
            "pages": [
                {"text": "arXiv:1104.2066v3 [quant-ph]"}
            ],
        }

        self.assertEqual(
            extract_arxiv_identifier(document),
            "1104.2066",
        )

    def test_extract_from_filename(self):
        document = {
            "filename": "1104.2066v3.pdf",
            "metadata": {"title": "", "author": ""},
            "pages": [{"text": "Quantum theory"}],
        }

        self.assertEqual(
            extract_arxiv_identifier(document),
            "1104.2066",
        )

    def test_conflicting_first_page_identifiers(self):
        document = {
            "filename": "paper.pdf",
            "metadata": {"title": "", "author": ""},
            "pages": [
                {
                    "text": (
                        "arXiv:1104.2066\n"
                        "arXiv:1205.1234"
                    )
                }
            ],
        }

        self.assertIsNone(
            extract_arxiv_identifier(document)
        )

    def test_no_identifier(self):
        document = {
            "filename": "paper.pdf",
            "metadata": {"title": "", "author": ""},
            "pages": [{"text": "No identifier here."}],
        }

        self.assertIsNone(
            extract_arxiv_identifier(document)
        )


    def test_identifier_in_body_is_ignored(self):
        document = {
            "filename": "paper.pdf",
            "metadata": {},
            "pages": [{
                "text": (
                    "A New Theory\n" * 15
                    + "We extend arXiv:1104.2066."
                )
            }],
        }

        self.assertIsNone(
            extract_arxiv_identifier(document)
        )

    def test_header_filename_conflict(self):
        document = {
            "filename": "1104.2066v3.pdf",
            "metadata": {},
            "pages": [{
                "text": "arXiv:1205.1234"
            }],
        }

        self.assertIsNone(
            extract_arxiv_identifier(document)
        )

    def test_filename_fallback_with_body_citation(self):
        document = {
            "filename": "1104.2066v3.pdf",
            "metadata": {},
            "pages": [{
                "text": (
                    "Reformulating Quantum Theory\n" * 15
                    + "See arXiv:1205.1234."
                )
            }],
        }

        self.assertEqual(
            extract_arxiv_identifier(document),
            "1104.2066",
        )

    def test_retains_arxiv_stamp_beyond_the_header(self):
        stamp = "arXiv:1705.04779v1 [physics.data-an] 13 May 2017"
        document = {
            "filename": "1705.04779.pdf",
            "metadata": {},
            "pages": [{"text": "Article text\n" * 20 + stamp}],
        }

        self.assertEqual(extract_arxiv_stamp(document, "1705.04779"), stamp)

    def test_extracts_identifier_from_stamp_beyond_the_header(self):
        stamp = "arXiv:1706.03762v7  [cs.CL]  2 Aug 2023"
        document = {
            "filename": "paper.pdf",
            "metadata": {},
            "pages": [{"text": "Article text\n" * 20 + stamp}],
        }

        self.assertEqual(extract_arxiv_identifier(document), "1706.03762")

    def test_filename_alone_does_not_supply_arxiv_stamp_evidence(self):
        document = {
            "filename": "1705.04779.pdf",
            "metadata": {},
            "pages": [{"text": "Characterizing Time Series via Complexity-Entropy Curves"}],
        }

        self.assertIsNone(extract_arxiv_stamp(document, "1705.04779"))


if __name__ == "__main__":
    unittest.main()

"""Tests for the optional GROBID backend. They run without GROBID or Java."""

import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from paper_organiser import grobid
from paper_organiser.batch import analyse_folder
from paper_organiser.crossref import look_up


def tei(author="", date=""):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>
<titleStmt><title level="a" type="main">Example paper</title></titleStmt>
<publicationStmt><publisher/>{date}</publicationStmt>
<sourceDesc><biblStruct><analytic>{author}</analytic></biblStruct></sourceDesc>
</fileDesc></teiHeader></TEI>"""


AUTHOR = (
    "<author><persName><forename>Ada</forename><forename>B</forename>"
    "<surname>Example</surname></persName></author>"
)
DATE = '<date type="published" when="2023-08-02">2 Aug 2023</date>'


def analyse(header, *pages, title="", author="", embedded=(), **options):
    filename = "paper.pdf"
    document = {
        "filename": filename,
        "metadata": {"title": title, "author": author},
        "embedded_publication": list(embedded),
        "pages": [
            {"page_number": number, "text": text}
            for number, text in enumerate(pages, start=1)
        ],
    }
    with patch(
        "paper_organiser.grobid.extract_pdf_information", return_value=document
    ):
        return grobid.analyse_pdf_with_grobid(filename, lambda path: header, **options)


class TestParseHeader(unittest.TestCase):
    def test_reads_author_title_and_date(self):
        self.assertEqual(
            grobid.parse_header(tei(AUTHOR, DATE)),
            {
                "title": "Example paper",
                "authors": ["Ada B Example"],
                "year": "2023",
                "date_text": "2 Aug 2023",
            },
        )

    def test_skips_an_author_without_a_surname(self):
        unnamed = "<author><affiliation>Example University</affiliation></author>"
        header = grobid.parse_header(tei(unnamed + AUTHOR))
        self.assertEqual(header["authors"], ["Ada B Example"])

    def test_rejects_a_doctype(self):
        with self.assertRaises(ValueError):
            grobid.parse_header("<!DOCTYPE TEI><TEI/>")


class TestYearChoice(unittest.TestCase):
    def test_arxiv_identifier_overrides_the_revision_date(self):
        stamp = "arXiv:1706.03762v7  [cs.CL]  2 Aug 2023"
        result = analyse(tei(AUTHOR, DATE), "Article text\n" * 20 + stamp)
        self.assertEqual(result["arxiv_submission_year"], 2017)
        self.assertEqual(result["verification_response"]["publication_year"], "")
        self.assertEqual(result["verification_response"]["evidence"], stamp)

    def test_grobid_date_keeps_its_source_line(self):
        result = analyse(tei(AUTHOR, DATE), "A title\nPublished: 2 Aug 2023")
        verification = result["verification_response"]
        self.assertEqual(verification["publication_year"], "2023")
        self.assertEqual(verification["evidence"], "Published: 2 Aug 2023")

    def test_falls_back_to_a_dated_publication_line(self):
        line = "Journal of Example Research 12 (2011) 2825-2830"
        result = analyse(tei(AUTHOR), f"{line}\nAs shown by Other (2009)")
        verification = result["verification_response"]
        self.assertEqual(verification["publication_year"], "2011")
        self.assertEqual(verification["evidence"], line)

    def test_ignores_citations_and_lines_with_two_years(self):
        text = "As shown by Other (2009)\nJournal of Examples, 2010, 2011"
        verification = analyse(tei(AUTHOR), text)["verification_response"]
        self.assertEqual(verification["publication_year"], "")

    def test_missing_author_is_an_unusable_response(self):
        self.assertIsNone(analyse(tei(), "Text")["initial_response"])


    def test_uses_embedded_publisher_details(self):
        for detail, year in (
            ("Published: 2012", "2012"),
            ("Subject: 2016 IEEE Conference on Examples", "2016"),
            ("coverDate: 2013-05-01", "2013"),
        ):
            with self.subTest(detail):
                verification = analyse(tei(AUTHOR), "Text", embedded=[detail])[
                    "verification_response"
                ]
                self.assertEqual(verification["publication_year"], year)
                self.assertEqual(verification["evidence"], detail)

    def test_ignores_embedded_text_that_does_not_date_the_paper(self):
        details = [
            "Subject: A survey of elections in 2010",
            "Subject: Journal of Examples, doi:10.1038/sdata.2016.18",
        ]
        verification = analyse(tei(AUTHOR), "Text", embedded=details)[
            "verification_response"
        ]
        self.assertEqual(verification["publication_year"], "")

    def test_uses_the_papers_own_citation(self):
        line = "A. Example (1950) Example paper. Mind 49: 433-460."
        verification = analyse(tei(AUTHOR), line)["verification_response"]
        self.assertEqual(verification["publication_year"], "1950")

    def test_uses_a_year_alone_on_both_pages(self):
        one_page = analyse(tei(AUTHOR), "Text\n1970", "More text")
        both = analyse(tei(AUTHOR), "Text\n1970", "More text\n1970")
        self.assertEqual(one_page["verification_response"]["publication_year"], "")
        self.assertEqual(both["verification_response"]["publication_year"], "1970")

    def test_looser_dates_always_carry_a_warning(self):
        for text, year in (
            ("IEEE\nVOL.\nIT-22,\nNO.\n6, NOVEMBER\n1976\nA title", "1976"),
            ("Statistics 9. Copy-\nright 2010 by the authors.", "2010"),
            ("(~) 1993 Association for Examples", "1993"),
            ("November 2–4, 2016 • Savannah, GA, USA", "2016"),
        ):
            with self.subTest(text):
                verification = analyse(tei(AUTHOR), text)["verification_response"]
                self.assertEqual(verification["publication_year"], year)
                self.assertTrue(verification["year_warnings"])

    def test_warns_when_dates_disagree(self):
        stamp = "arXiv:1412.6980v9  [cs.LG]  30 Jan 2017"
        result = analyse(
            tei(AUTHOR), f"Published as a conference paper at ICLR 2015\n{stamp}"
        )
        self.assertEqual(result["arxiv_submission_year"], 2014)
        warning, = result["verification_response"]["year_warnings"]
        self.assertIn("ICLR 2015", warning)


class TestAuthorChoice(unittest.TestCase):
    def first_author(self, *arguments, **options):
        return analyse(*arguments, **options)["initial_response"]["first_author"]

    def test_skips_a_journal_editor(self):
        editor = (
            "<author><persName><forename>R</forename><surname>Gaines</surname>"
            "</persName></author>"
        )
        page = "Operating\nR. Gaines\nSystems\nEditor\nExample paper\nAda B Example"
        self.assertEqual(self.first_author(tei(editor + AUTHOR), page), "Ada B Example")

    def test_reads_a_byline(self):
        self.assertEqual(
            self.first_author(tei(), "EXAMPLE PAPER\nBy A. M. TURING.\nText"),
            "A. M. TURING",
        )

    def test_embedded_author_must_appear_on_page_one(self):
        self.assertEqual(
            self.first_author(tei(), "Title\nAda Example", author="Ada Example, B C"),
            "Ada Example",
        )
        result = analyse(tei(), "Title", author="Design Team")
        self.assertIsNone(result["initial_response"])


class TestTitleChoice(unittest.TestCase):
    def test_embedded_title_must_appear_on_page_one(self):
        header = tei(AUTHOR).replace("Example paper", "")
        for text, expected in (("A Real\nTitle", "A Real Title"), ("Text", "")):
            with self.subTest(text):
                result = analyse(header, text, title="A Real Title")
                self.assertEqual(result["initial_response"]["title"], expected)


class TestCrossref(unittest.TestCase):
    def record(self, year, title="Example paper", family="Example"):
        return {
            "DOI": f"10.1000/{year}",
            "type": "journal-article",
            "title": [title],
            "author": [{"given": "Ada", "family": family}],
            "published-print": {"date-parts": [[year]]},
            "published-online": {"date-parts": [[year - 1]]},
            "issued": {"date-parts": [[year - 1]]},
        }

    def test_doi_record_supplies_the_journal_issue_year(self):
        with patch(
            "paper_organiser.crossref._get", return_value=self.record(2020)
        ) as get:
            result = analyse(
                tei(AUTHOR), "doi:10.1000/2020.", online_lookup=True
            )
        self.assertTrue(get.call_args.args[0].endswith("/works/10.1000/2020"))
        verification = result["verification_response"]
        self.assertEqual(verification["journal_issue_year"], "2020")
        self.assertEqual(verification["online_publication_year"], "2019")
        self.assertEqual(verification["year_warnings"], [])

    def test_rejects_a_record_for_another_paper(self):
        for record in (
            self.record(2020, title="Something else entirely"),
            self.record(2020, family="Other"),
        ):
            with patch("paper_organiser.crossref._get", return_value=record):
                self.assertIsNone(look_up("Example paper", "Ada Example", "10.1000/1"))

    def test_title_search_uses_the_earliest_version_and_warns(self):
        items = {"items": [self.record(1983), self.record(1970)]}
        with patch("paper_organiser.crossref._get", return_value=items):
            fields = look_up("Example paper", "Ada Example")
        self.assertEqual(fields["journal_issue_year"], "1970")
        self.assertTrue(fields["warnings"])

    def test_failed_lookup_keeps_the_offline_year(self):
        with patch("paper_organiser.crossref._get", side_effect=OSError("offline")):
            result = analyse(
                tei(AUTHOR, DATE), "doi:10.1000/1", online_lookup=True
            )
        self.assertEqual(
            result["verification_response"]["publication_year"], "2023"
        )
        self.assertIn("offline", result["verification_attempts"][0])

    def test_no_lookup_by_default(self):
        with patch("paper_organiser.crossref._get") as get:
            analyse(tei(AUTHOR), "doi:10.1000/1")
        get.assert_not_called()


class TestBatch(unittest.TestCase):
    def test_uses_a_separate_checkpoint(self):
        analysis = analyse(tei(AUTHOR, DATE), "Published: 2 Aug 2023")
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("paper_organiser.batch.load_grobid"),
            patch(
                "paper_organiser.batch.analyse_pdf_with_grobid",
                return_value=analysis,
            ),
        ):
            (Path(folder) / "paper.pdf").write_bytes(b"test PDF")
            result, = analyse_folder(folder, backend="grobid")
            checkpoint = Path(folder) / "paper_organiser_results_grobid.json"
            saved = json.loads(checkpoint.read_text(encoding="utf-8"))
            self.assertFalse((Path(folder) / "paper_organiser_results.json").exists())

        self.assertEqual(result["proposed_filename"], "Example_2023_01.pdf")
        self.assertEqual(result["status"], "Check evidence")
        self.assertEqual(saved["settings"]["backend"], "grobid")

    def test_rejects_unknown_backend_and_ocr(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                analyse_folder(folder, backend="other")
            with self.assertRaises(ValueError):
                analyse_folder(folder, backend="grobid", ocr_tessdata_path=folder)
            with self.assertRaises(ValueError):
                analyse_folder(folder, online_lookup=True)


class TestRequirements(unittest.TestCase):
    def test_windows_gets_a_clear_error(self):
        with patch("paper_organiser.grobid.platform.system", return_value="Windows"):
            with self.assertRaisesRegex(RuntimeError, "macOS and Linux"):
                grobid.setup()


if __name__ == "__main__":
    unittest.main()

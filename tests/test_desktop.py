import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

try:
    if __package__:
        from .cv_fixture import sample_pdf
    else:
        from cv_fixture import sample_pdf
    from desktop_frontend import main as ui
    from desktop_frontend.storage import master, office_path, master_text, PreviewError, pdfium
    from docx import Document
except ModuleNotFoundError as exc:
    if exc.name not in ("PySide6", "pypdfium2", "docx"):
        raise
    raise unittest.SkipTest("Install desktop_frontend/requirements.txt")


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "master.db"

    def test_legacy_pdf_migration(self):

        sample = self.db.with_suffix(".pdf")
        sample.write_bytes(sample_pdf())
        with closing(sqlite3.connect(self.db)) as db, db:

            db.execute("CREATE TABLE master (id INTEGER PRIMARY KEY, name TEXT, pdf BLOB)")
            db.execute("INSERT INTO master VALUES(1, ?, ?)", (sample.name, sample.read_bytes()))
        invalid = self.db.with_name("invalid.pdf")
        invalid.write_bytes(b"invalid")
        with self.assertRaises((pdfium.PdfiumError, ValueError)):
            master(self.db, invalid)
        name, image = master(self.db)
        self.assertFalse(image.isNull())
        self.assertEqual(name, sample.name)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT pdf FROM master").fetchall(), [(sample.read_bytes(),)])

    def test_paste_conversion(self):
        window = ui.Window(self.db)
        window.wait_for_save()
        self.app.processEvents()
        panel = window.paste
        for invalid in ("", "  \n", "x" * (panel.LIMIT + 1)):
            panel.editor.setPlainText(invalid)
            self.assertFalse(panel.button.isEnabled())
        panel.editor.setPlainText("x" * panel.LIMIT)
        self.assertTrue(panel.button.isEnabled())
        jd = "Analyst\nUse C++ and check x < y & z > 0"
        panel.editor.setPlainText(jd)
        panel.button.click()
        self.assertIn("upload", panel.notice.text())
        window.sidebar.preview.original = ui.QPixmap(10, 10)
        with patch.object(ui, "Conversion") as worker, patch.object(window.results, "request") as request:
            panel.button.click()
            request.assert_not_called()
            worker.return_value.start.assert_called_once()
            database, job = worker.call_args.args
            self.assertEqual(database, self.db)
            self.assertEqual(job["description"], jd)
            self.assertTrue(job["id"].startswith("paste-"))
            self.assertTrue(panel.editor.isReadOnly())
            self.assertFalse(window.bar.isEnabled())
            window.failure("Try again")
            window.done()
            self.assertTrue(panel.button.isEnabled())
            panel.button.click()
            window.success("example.docx")
            window.done()
            self.assertFalse(panel.open_file.isHidden())
            self.assertTrue(window.bar.isEnabled())
            panel.editor.setPlainText("Another job")
            self.assertTrue(panel.open_file.isHidden())
            self.assertTrue(panel.button.isEnabled())

    def test_search_and_selection(self):
        window = ui.Window(self.db)
        window.wait_for_save()
        self.app.processEvents()
        window.grab()
        results = window.results
        jobs = [dict(company="Example", title=f"Developer {i}", location="SG",
                     url="file:///blocked", description=f"<p>Job {i}</p><script>ignored</script>")
                for i in range(2)]
        with patch.object(results, "request") as request:
            go = window.bar.findChild(ui.QPushButton, "go")
            go.click()
            request.assert_not_called()
            window.bar.findChild(ui.QLineEdit, "roleInput").setText(" C++ ")
            go.click()
            self.assertEqual(request.call_args.args[1], dict(role="C++", location="", page=1))
            results.populate(dict(jobs=jobs, total=12, page=1, pages=2))
            results.buttons[1].click()
            detail = results.detail.widget()
            self.assertEqual(detail.findChild(ui.QLabel, "copy").text(), "Job 1")
            self.assertFalse(detail.findChild(ui.QPushButton).isEnabled())
            convert = detail.findChild(ui.QPushButton, "convert")
            self.assertTrue(convert.isEnabled())
            convert.click()
            self.assertIn("upload", results.notice.text())
            results.next.click()
            self.assertEqual(request.call_args.args[1]["page"], 2)
            results.populate({})
            self.assertIn("unavailable", results.status.text())
            results.populate(dict(jobs=[], total=0, page=1, pages=0, synced=1))
            self.assertIn("No matching", results.status.text())
            self.assertIs(window.currentWidget(), results)
            results.home_button.click()
            self.assertEqual(window.currentIndex(), 0)
            self.assertEqual(window.bar.findChild(ui.QLineEdit, "roleInput").text(), "C++")

    def test_boolean_search_mode(self):
        window = ui.Window(self.db)
        window.wait_for_save()
        self.app.processEvents()
        bar, results = window.bar, window.results
        mode = bar.findChild(ui.QComboBox, "searchMode")
        go = bar.findChild(ui.QPushButton, "go")
        query = bar.findChild(ui.QLineEdit, "booleanInput")
        domains = bar.findChild(ui.QLineEdit, "domainsInput")
        self.assertEqual(mode.currentIndex(), 0)
        self.assertTrue(domains.isHidden())
        with patch.object(results, "request") as request:
            mode.setCurrentIndex(1)
            self.assertFalse(domains.isHidden())
            go.click()
            request.assert_not_called()
            query.setText("engineer AND Singapore")
            domains.setText("jobs.example.org")
            go.click()
            request.assert_called_once_with(
                "api/web-search", {"query": "engineer AND Singapore", "domains": "jobs.example.org"},
                results.populate_web, post=True)
            self.assertIs(window.currentWidget(), results)
            results.populate_web({
                "results": [{"title": "Engineer", "domain": "jobs.example.org",
                             "url": "https://jobs.example.org/posting", "snippet": "Use x < y & z > 0"}],
                "candidates": 2,
                "usage": {"input_tokens": 4, "output_tokens": 10},
            })
            self.assertIn("1 of 2", results.status.text())
            detail = results.detail.widget()
            self.assertEqual(detail.findChild(ui.QLabel, "copy").text(), "Use x < y & z > 0")
            self.assertIsNone(detail.findChild(ui.QPushButton, "convert"))
            self.assertTrue(detail.findChild(ui.QPushButton).isEnabled())
            self.assertTrue(results.next.isHidden())
            results.home_button.click()
            self.assertEqual(mode.currentIndex(), 1)
            self.assertEqual(query.text(), "engineer AND Singapore")
            mode.setCurrentIndex(0)
            bar.findChild(ui.QLineEdit, "roleInput").setText("Engineer")
            go.click()
            request.assert_called_with("search", {"role": "Engineer", "location": "", "page": 1},
                                       results.populate)

    def test_docx_pdf_pair(self):
        try:
            office_path()
        except PreviewError:
            self.skipTest("Local LibreOffice required for rendering")
        path = self.db.with_name("Example CV.docx")
        doc = Document()
        doc.add_heading("Software Engineer", 0)
        doc.add_paragraph("Created a Python search API.")
        doc.add_page_break()
        doc.add_heading("Education", 1)
        doc.add_paragraph("Example University")
        doc.save(path)
        original = path.read_bytes()
        name, image = master(self.db, path)
        self.assertEqual(name, path.name)
        self.assertFalse(image.isNull())
        with closing(sqlite3.connect(self.db)) as db:
            saved, pdf = db.execute("SELECT docx, pdf FROM master").fetchone()
        self.assertEqual(saved, original)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        with pdfium.PdfDocument(pdf) as preview:
            self.assertEqual(len(preview), 2)
        self.assertIn("Example University", master_text(self.db)["paragraphs"].values())
        sidebar = ui.Sidebar(self.db)
        sidebar.worker.wait()
        self.app.processEvents()
        self.assertEqual(sidebar.counter.text(), "1 / 2")
        sidebar.next.click()
        sidebar.worker.wait()
        self.app.processEvents()
        self.assertEqual(sidebar.counter.text(), "2 / 2")
        self.assertFalse(sidebar.next.isEnabled())
        path.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            master(self.db, path)
        with patch("desktop_frontend.storage.to_pdf", side_effect=PreviewError("failed")):
            with self.assertRaises(PreviewError):
                master(self.db, path)
        with patch("desktop_frontend.storage.to_pdf", side_effect=AssertionError):
            self.assertEqual(master(self.db)[0], name)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT docx, pdf FROM master").fetchone(), (original, pdf))

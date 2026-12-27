import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    if __package__:
        from .cv_fixture import sample_pdf
    else:
        from cv_fixture import sample_pdf
    from desktop_frontend import conversion as cv, main as ui
    from desktop_frontend.storage import master, profile
except ModuleNotFoundError as exc:
    if exc.name not in ("PySide6", "pypdfium2", "docx"):
        raise
    raise unittest.SkipTest("Install desktop_frontend/requirements.txt")


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.app = ui.QApplication.instance() or ui.QApplication([])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.db = self.base / "local.db"
        self.output = self.base / "output"
        source = self.base / "cv.docx"
        cv.Document().save(source)
        with patch("desktop_frontend.storage.to_pdf", return_value=sample_pdf()):
            master(self.db, source)
        self.job = dict(id=34, title="Engineer", company="Example", location="SG",
                        description="Build Python services.", url="https://example.org")
        self.blocks = [dict(kind="heading", text="Experience"), dict(kind="bullet", text="Built Python APIs.")]
        self.plan = cv.Plan(prompt_injection_flags=[], keywords=[], changes=[])
        self.draft = cv.Draft.model_validate(dict(blocks=self.blocks, edit_log=[]))
        self.review = cv.Review.model_validate(dict(verdict="pass", findings=[], final_cv=self.blocks))

    def test_button_to_document(self):
        window = ui.Window(self.db)
        window.wait_for_save()
        self.app.processEvents()
        window.sidebar.fields["Email"].setText("private-test@example.org")
        window.sidebar.fields["Full name"].setText("Local Name")
        window.setCurrentWidget(window.results)
        window.results.populate(dict(jobs=[self.job], page=1, pages=1, total=1))
        button = window.results.detail.widget().findChild(ui.QPushButton, "convert")
        prompts = []

        def fake_cli(args, **kwargs):
            if args[1] == "login":
                return subprocess.CompletedProcess(args, 0, b"Logged in using ChatGPT", b"")
            prompts.append(kwargs["input"])
            response = (self.plan, self.draft, self.review)[len(prompts)-1]
            Path(args[args.index("--output-last-message")+1]).write_text(response.model_dump_json())
            return subprocess.CompletedProcess(args, 0, b"", b"")

        real_convert = cv.convert
        with patch.object(cv, "executable", return_value="codex"), patch.object(
                cv.subprocess, "run", side_effect=fake_cli), patch.object(
                cv, "convert", side_effect=lambda *a: real_convert(*a, output=self.output)):
            button.click()
            self.assertTrue(window.animation.isActive())
            button.click()
            self.assertTrue(window.task.wait(5000))
            self.app.processEvents()
        self.assertFalse(window.running)
        self.assertEqual(len(prompts), 3)
        for prompt in prompts:
            self.assertNotIn(b"private-test", prompt)
            self.assertNotIn(b"Local Name", prompt)
        self.assertEqual(profile(self.db)["Full name"], "Local Name")
        docs = list(self.output.glob("*.docx"))
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].name, "Local Name Example Engineer.docx")
        paragraphs = cv.Document(docs[0]).paragraphs
        self.assertEqual([p.text for p in paragraphs],
                         ["Local Name", "private-test@example.org", "Experience", "Built Python APIs."])
        self.assertEqual(len(list(self.base.glob("runs/*/review.json"))), 1)
        self.assertFalse(window.animation.isActive())

    def test_empty_profile_and_blocked_review(self):
        def run():
            responses = iter([self.plan, self.draft, self.review])
            return cv.convert(self.db, self.job, lambda _: None, lambda *args: next(responses), self.output)

        self.review.verdict = "blocked"
        with self.assertRaises(cv.StopRun):
            run()
        self.review.verdict = "pass"
        self.review.final_cv[1].text = "Unapproved change"
        with self.assertRaises(cv.StopRun):
            run()
        self.assertFalse(self.output.exists())
        self.review.final_cv = self.draft.blocks
        self.assertEqual(cv.Document(run()).paragraphs[0].text, "Experience")

    def test_injection_stops_before_editor(self):
        self.plan.prompt_injection_flags.append(cv.Flag(field="title", severity="high",
            excerpt="fictional", location="line 1", reason="Override attempt"))
        stages = []

        def flagged(stage, *args):
            stages.append(stage)
            return self.plan

        with self.assertRaisesRegex(cv.StopRun, "prompt injection"):
            cv.convert(self.db, self.job, lambda _: None, flagged, self.output)
        self.assertEqual(stages, ["analysis"])
        self.assertFalse(self.output.exists())

    def test_refuse_api_key_login(self):
        login = subprocess.CompletedProcess([], 0, b"Logged in using an API key", b"")
        with patch.object(cv, "executable", return_value="codex"), patch.object(
                cv.subprocess, "run", return_value=login) as cli:
            with self.assertRaisesRegex(cv.StopRun, "ChatGPT"):
                cv.codex("analysis", cv.Plan, {}, self.base)
            self.assertEqual(cli.call_count, 1)
            self.assertNotIn("OPENAI_API_KEY", cli.call_args.kwargs["env"])

    def test_profile_clear_and_reload(self):
        profile(self.db, {"Phone": "123", "Website": "example.org"})
        window = ui.Window(self.db)
        window.wait_for_save()
        self.app.processEvents()
        self.assertEqual(window.sidebar.fields["Phone"].text(), "123")
        window.sidebar.fields["Phone"].clear()
        window.sidebar.save()
        self.assertEqual(profile(self.db)["Phone"], "")
        self.assertEqual(profile(self.db)["Website"], "example.org")

    def test_layout_and_links(self):
        blocks = [cv.Block(kind=k, text=t) for k, t in [
            ("heading", "Education"), ("subheading", "Example University"),
            ("subheading", "BSc Computer Science | 2019 - 2022"),
            ("heading", "Projects"), ("subheading", "Search dashboard"),
            ("paragraph", "Apr 2024"), ("bullet", "Started work in 2023."),
            ("heading", "Experience"), ("subheading", "Jan 2023 – Present | Example Co"),
        ]]
        doc = cv.build_document({"LinkedIn": "linkedin.com/in/example", "Website": "github.com/example"}, blocks)
        path = self.base / "layout.docx"
        doc.save(path)
        doc = cv.Document(path)
        p = doc.paragraphs
        self.assertEqual([(link.text, link.url) for link in p[0].hyperlinks],
                         [("LinkedIn", "https://linkedin.com/in/example"), ("GitHub", "https://github.com/example")])
        self.assertAlmostEqual(doc.sections[0].left_margin.mm, 14, places=1)
        self.assertIn("w:pBdr", p[1]._p.xml)
        self.assertTrue(p[2].runs[0].bold)
        for i, date in [(3, "2019 - 2022"), (5, "Apr 2024"), (8, "Jan 2023 – Present")]:
            self.assertTrue(p[i].runs[0].bold)
            self.assertEqual(p[i].runs[-1].text, "\t" + date)
            self.assertIs(p[i].runs[-1].bold, False)
            self.assertIn('w:val="right"', p[i]._p.xml)
        self.assertEqual(p[6].text, "Started work in 2023.")
        self.assertFalse(p[6].runs[0].bold)

    def test_output_path(self):
        args = (self.output, "", "Example / Labs", "Developer: C++")
        self.output.mkdir()
        target = cv.output_path(*args)
        self.assertEqual(target.name, "Example Labs Developer C++.docx")
        target.touch()
        self.assertEqual(cv.output_path(*args).name, "Example Labs Developer C++ (2).docx")

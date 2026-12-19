"""Exercise draft decisions against a local page in an isolated browser context."""

import io
import json
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_packages import ROOT, build, fixture

import write_drafts
from mail_common import existing, verify_one
from mail_session import HOME, MailError, browser, open_home


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.manager = browser({})
            cls.browser = cls.manager.__enter__()
        except (ImportError, OSError) as exc:
            raise unittest.SkipTest("Install Playwright and Chromium to run browser tests") from exc
        except Exception as exc:
            if "Executable doesn't exist" in str(exc):
                raise unittest.SkipTest("Install the matching Chromium build") from exc
            raise

    @classmethod
    def tearDownClass(cls):
        cls.manager.__exit__(None, None, None)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = fixture(Path(tmp.name))
        self.job = self.cfg["jobs"][0]
        build(self.cfg, self.job)
        self.ctx = self.browser.new_context(service_workers="block")
        self.addCleanup(self.ctx.close)
        self.ctx.set_default_timeout(3000)
        html = (ROOT / "tests/mailbox.html").read_text(encoding="utf-8")
        self.ctx.route(
            "**/*",
            lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8")
            if route.request.url == HOME
            else route.abort(),
        )
        self.ctx.set_offline(True)
        self.page = open_home(self.ctx, HOME)
        mock = patch.object(write_drafts, "mailbox", lambda cfg: nullcontext((self.ctx, HOME)))
        mock.start()
        self.addCleanup(mock.stop)

    def run_mode(self, name="write"):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(write_drafts.run(self.cfg, name), 0)
        return output.getvalue()

    def storage(self, key):
        return self.page.evaluate("key => localStorage.getItem(key)", key)

    def test_save_readback_and_skip(self):
        self.assertIn('"saved": true', self.run_mode())
        rows = existing(self.page)
        self.assertEqual(len(rows), 1)
        self.assertTrue(all(verify_one(self.page, self.cfg, self.job, rows).values()))
        self.assertIn("SKIP_DUPLICATE", self.run_mode())
        self.assertEqual(self.storage("clicks"), "1")
        self.assertIsNone(self.storage("sent"))

    def test_read_only_duplicates(self):
        self.cfg["remove_old_emails"] = ["hr@example.com"]
        raw = json.dumps(
            [{"id": "a", "to": "hr@example.com"}, {"id": "b", "to": "otherhr@example.com"}]
        )
        self.page.evaluate("v => localStorage.setItem('drafts', v)", raw)
        self.assertIn("EXISTING hr@example.com 1", self.run_mode("dedup"))
        self.assertIn("SKIP_DUPLICATE", self.run_mode())
        self.assertEqual(self.storage("drafts"), raw)
        self.assertIsNone(self.storage("clicks"))
        self.assertIsNone(self.storage("sent"))

    def test_bad_fields_never_click_save(self):
        for mode in ("wrong-to", "wrong-cc", "extra", "subject", "phone", "rename", "paged"):
            with self.subTest(mode=mode):
                self.page.evaluate("m => localStorage.setItem('mode',m)", mode)
                with self.assertRaises(MailError):
                    self.run_mode()
                self.assertIsNone(self.storage("clicks"))
                self.assertIsNone(self.storage("sent"))

    def test_no_cc_and_single_resume(self):
        self.job.update(cc="", attach_report=False, attach_materials=[], folder="only-resume")
        build(self.cfg, self.job)
        self.assertIn('"saved": true', self.run_mode())
        draft = json.loads(self.storage("drafts"))[0]
        self.assertEqual(draft["files"], [self.job["subject"] + ".pdf"])
        self.assertFalse(draft.get("cc"))
        self.assertIsNone(self.storage("sent"))

    def test_saved_content_must_match(self):
        self.page.evaluate("localStorage.setItem('mode','altered')")
        with self.assertRaisesRegex(MailError, "subject_ok"):
            self.run_mode()
        self.assertEqual(self.storage("clicks"), "1")
        self.assertIsNone(self.storage("sent"))

    def test_unconfirmed_save_never_reclicks(self):
        self.page.evaluate("localStorage.setItem('mode','not-saved')")
        with self.assertRaisesRegex(MailError, "SAVE_UNCONFIRMED"):
            self.run_mode()
        self.assertEqual(self.storage("clicks"), "1")
        self.assertIsNone(self.storage("sent"))

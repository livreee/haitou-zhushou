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

    def revised(self):
        from copy import deepcopy

        new = deepcopy(self.cfg)
        next_job = new["jobs"][0]
        next_job.update(
            folder="revision",
            paras=[
                "尊敬的招聘负责人：",
                "您好！我申请市场研究实习生。",
                "我参与了问卷设计与数据核对。",
                "随信附上简历，盼能获得面试机会。",
                "此致",
                "敬礼！",
                "测试同学",
                "电话：000-000-0000",
            ],
        )
        build(new, next_job)
        return new

    def test_preview_then_revise_exact_body_and_preserve_headers(self):
        from revise_drafts import pairs, update

        self.run_mode()
        new = self.revised()
        pair = pairs(self.cfg, new, None)[0]
        before = json.loads(self.storage("drafts"))

        def run(apply):
            return update(self.ctx, HOME, self.cfg, new, pair, apply=apply)

        self.page.evaluate("localStorage.setItem('mode','extra-save')")
        self.assertEqual(run(False)["status"], "ready_to_revise")
        self.assertEqual(before, json.loads(self.storage("drafts")))
        self.assertEqual(run(True)["status"], "revised")
        self.assertEqual(run(True)["status"], "already_current")
        after = json.loads(self.storage("drafts"))
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0]["html"].count("<div>"), 8)
        self.assertNotIn("<br>", after[0]["html"])
        self.assertIn("<!--editor-->", after[0]["html"])
        self.assertNotEqual(before[0].pop("html"), after[0].pop("html"))
        self.assertEqual(before, after)
        self.assertEqual(self.storage("clicks"), "2")
        self.assertIsNone(self.storage("sent"))

    def test_revise_rejects_user_changes_and_rich_content(self):
        from revise_drafts import pairs, update

        self.run_mode()
        new = self.revised()
        pair = pairs(self.cfg, new, None)[0]
        self.page.evaluate("localStorage.setItem('mode','rich')")
        with self.assertRaisesRegex(MailError, "REVIEW_RICH_TEXT"):
            update(self.ctx, HOME, self.cfg, new, pair, apply=True)
        self.page.evaluate("""()=>{
         const rows=drafts();rows[0].html+='<div>用户修改</div>';
         localStorage.setItem('drafts',JSON.stringify(rows));
         localStorage.removeItem('mode')
        }""")
        with self.assertRaisesRegex(MailError, "body_ok"):
            update(self.ctx, HOME, self.cfg, new, pair, apply=True)
        self.assertEqual(self.storage("clicks"), "1")
        self.assertIn("用户修改", self.storage("drafts"))

    def test_ambiguous_and_missing_revisions_never_create(self):
        from revise_drafts import pairs, update

        new = self.revised()
        pair = pairs(self.cfg, new, None)[0]
        for rows in ([], [{"id": str(i), "to": self.job["to"]} for i in (1, 2)]):
            self.page.evaluate("v=>localStorage.setItem('drafts',JSON.stringify(v))", rows)
            with self.assertRaisesRegex(MailError, "MISSING_OR_AMBIGUOUS"):
                update(self.ctx, HOME, self.cfg, new, pair, apply=True)
            self.assertEqual(json.loads(self.storage("drafts")), rows)
        self.assertIsNone(self.storage("clicks"))

    def test_reject_changed_revision_headers(self):
        from revise_drafts import pairs

        new = self.revised()
        new["jobs"][0]["cc"] = "changed@example.org"
        with self.assertRaisesRegex(MailError, "RECIPIENT_OR_SUBJECT_CHANGED"):
            pairs(self.cfg, new, None)
        new["jobs"][0]["cc"] = self.job["cc"]
        with self.assertRaisesRegex(MailError, "CHECK_SELECTED_KEYS"):
            pairs(self.cfg, new, ["missing"])

    def test_cross_page_duplicates_and_reopen_first_page(self):
        self.run_mode()
        self.page.evaluate("""()=>{
          const rows=drafts();
          rows.push({id:'2',to:'someone@example.org'}, {id:'3',to:'last@example.org'});
          localStorage.setItem('drafts',JSON.stringify(rows));
          localStorage.setItem('mode','pages')
        }""")
        rows = existing(self.page)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(verify_one(self.page, self.cfg, self.job, rows).values()))
        self.job["to"] = "last@example.org"
        self.assertIn("SKIP_DUPLICATE", self.run_mode())
        self.assertEqual(self.storage("clicks"), "1")

    def test_empty_initial_render_not_mistaken_for_no_duplicate(self):
        self.page.evaluate(
            """v=>{
          localStorage.setItem('drafts',JSON.stringify([{id:'1',to:v}]));
          localStorage.setItem('mode','slow')
        }""",
            self.job["to"],
        )
        self.assertIn("SKIP_DUPLICATE", self.run_mode())
        self.assertIsNone(self.storage("clicks"))

    def test_upload_rows_before_save_and_stored_names_after(self):
        self.page.evaluate("localStorage.setItem('mode','upload')")
        self.assertIn('"saved": true', self.run_mode())
        self.assertIsNone(self.storage("sent"))

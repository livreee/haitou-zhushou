"""Synthetic fixtures only. Run with python -m unittest discover -s tests -v."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_packs import build
from check_environment import external_probe
from mail_common import matches
from mail_session import MailError, save_state, state_path, trusted_url
from packages import check_pack, load_config


ROOT = Path(__file__).resolve().parents[1]


def fixture(base):
    template = json.loads((ROOT / "assets/config.template.json").read_text(encoding="utf-8"))
    job = template["jobs"][0]
    template.update(sender_phone="000-000-0000", own_report_pdf="报告.pdf")
    job.update(
        subject="林同学+调研",
        paras=["您好！", "测试 <示例> & 资料", "", "电话：000-000-0000"],
        cc="cc@example.org",
        attach_report=True,
        attach_materials=["样本.txt"],
    )
    for name in ("简历.pdf", "报告.pdf", "样本.txt"):
        (base / name).write_bytes(b"%PDF-1.4\n" + name.encode())
    source = base / "config.json"
    source.write_text(json.dumps(template, ensure_ascii=False), encoding="utf-8-sig")
    return load_config(source)


class LocalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = fixture(self.base)
        self.job = self.cfg["jobs"][0]

    def test_build_and_reuse_is_exact(self):
        self.assertEqual(build(self.cfg, self.job), "BUILT")
        self.assertEqual(build(self.cfg, self.job), "UNCHANGED")
        files = check_pack(self.cfg, self.job)
        self.assertEqual(
            [item.name for item in files],
            ["林同学+调研.pdf", "本人报告_报告.pdf", "附加材料_样本.txt"],
        )
        self.assertEqual(files[0].read_bytes(), (self.base / "简历.pdf").read_bytes())
        files[0].write_bytes(b"changed")
        with self.assertRaises(ValueError):
            build(self.cfg, self.job)
        self.assertEqual(files[0].read_bytes(), b"changed")

    def test_mixed_batch_and_missing_attachment(self):
        self.cfg["jobs"].extend(
            [
                dict(self.job, folder="缺件", attach_materials=["不存在.pdf"]),
                dict(self.job, folder="无邮箱", to=""),
                dict(self.job, folder="另一岗", attach_report=False, attach_materials=[]),
            ]
        )
        path = self.cfg.pop("_source")
        path.write_text(json.dumps(self.cfg), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(ROOT / "scripts/build_packs.py"),
                "--config",
                str(path),
            ],
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("PACKS_DONE: 2", result.stdout)
        self.assertIn("NO_EMAIL_JOBS: 1", result.stdout)
        root = self.base / "投递包"
        self.assertEqual({f.name for f in root.iterdir()}, {self.job["folder"], "另一岗"})
        self.assertEqual(len(list((root / "另一岗").iterdir())), 3)

    def test_invalid_inputs_leave_no_outputs(self):
        for change in (
            {"folder": "../other"},
            {"folder": r"C:\temp"},
            {"subject": "../test"},
            {"subject": "CON"},
            {"subject": "."},
            {"subject": "a/b"},
            {"to": "a@example.org\ninvalid"},
            {"cc": "two@example.org,one@example.org"},
            {"paras": ["缺电话"]},
            {"attach_report": "false"},
            {"attach_materials": ["样本.txt", "样本.txt"]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                build(self.cfg, dict(self.job, **change))
        self.assertFalse((self.base / "投递包").exists())

    def test_exclude_private_configuration_and_session(self):
        state = self.base / "private" / "mail_state.json"
        state.parent.mkdir()
        state.write_text("{}", encoding="utf-8")
        with patch.dict(os.environ, {"MAIL_STATE_FILE": str(state)}):
            for name in ("config.json", str(state)):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    build(self.cfg, dict(self.job, attach_materials=[name]))

    def test_renamed_non_pdf_is_rejected(self):
        (self.base / "简历.pdf").write_text("not a pdf", encoding="utf-8")
        with self.assertRaises(ValueError):
            build(self.cfg, self.job)
        self.assertFalse((self.base / "投递包").exists())

    def test_no_stale_files_uploaded(self):
        build(self.cfg, self.job)
        file = check_pack(self.cfg, self.job)[0]
        (file.parent / "old.pdf").write_bytes(b"old")
        with self.assertRaises(ValueError):
            check_pack(self.cfg, self.job)

    def test_body_file(self):
        self.job.pop("paras")
        self.job["body_file"] = "正文.txt"
        (self.base / "正文.txt").write_text("测试\n000-000-0000", encoding="utf-8")
        build(self.cfg, self.job)
        check_pack(self.cfg, self.job)

    def test_dedup_matches_full_address(self):
        self.assertEqual(
            matches({"1": {"hr@example.org"}, "2": {"otherhr@example.org"}}, "HR@example.org"),
            ["1"],
        )

    def test_trusted_origin_only(self):
        self.assertEqual(trusted_url("https://exmail.qq.com/"), "https://exmail.qq.com/")
        for url in (
            "http://exmail.qq.com/",
            "https://exmail.qq.com.example.org/",
            "https://example.org@exmail.qq.com/",
        ):
            with self.assertRaises(MailError):
                trusted_url(url)

    def test_config_cannot_be_state(self):
        with (
            patch.dict(os.environ, {"MAIL_STATE_FILE": "config.json"}),
            self.assertRaises(MailError),
        ):
            state_path(self.cfg)
        with self.assertRaises(MailError):
            save_state(None, self.cfg["_source"], "https://exmail.qq.com/")

    def test_probe_requires_recent_timestamp(self):
        item = dict(id="session_auth", type="auth_probe", target="exmail.qq.com")
        evidence = dict(
            status="ready", reason_code="ok", check_type=item["type"], target=item["target"]
        )
        for timestamp, status in (
            ("2001-01-01T00:00:00Z", "unavailable"),
            ("badZ", "unavailable"),
            (datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "ready"),
        ):
            evidence["checked_at"] = timestamp
            result = external_probe("mail", item, {"mail": {"session_auth": evidence}})
            self.assertEqual(result["status"], status)

    def test_build_environment_has_no_mail_dependency(self):
        output = subprocess.check_output(
            [
                sys.executable,
                "-X",
                "utf8",
                str(ROOT / "scripts/check_environment.py"),
                "--capability",
                "build_packages",
            ],
            encoding="utf-8",
        )
        data = json.loads(output)
        self.assertEqual(data["status"], "ready")
        self.assertEqual([d["id"] for d in data["dependencies"]], ["python-runtime"])

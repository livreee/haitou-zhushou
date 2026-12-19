"""Local Playwright session for Tencent Exmail. Do not log session URLs."""

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from packages import local_path

LOGIN = "https://exmail.qq.com/cgi-bin/loginpage"
HOME = "https://exmail.qq.com/"


class MailError(Exception):
    """A short, safe user-facing error with no browser diagnostics."""


def trusted_url(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "exmail.qq.com"
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or "\\" in url
    ):
        raise MailError("UNEXPECTED_MAIL_ORIGIN")
    return url


def state_path(cfg):
    raw = os.environ.get("MAIL_STATE_FILE") or cfg.get("state_file")
    if not raw:
        raise MailError("STATE_PATH_REQUIRED")
    path = local_path(cfg, raw)
    if path.suffix.lower() != ".json" or path == cfg["_source"]:
        raise MailError("INVALID_STATE_PATH")
    return path


def read_state(path):
    if not path.is_file():
        raise MailError("LOGIN_REQUIRED")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not all(
        isinstance(data.get(k), list) for k in ("origins", "cookies")
    ):
        raise MailError("INVALID_STATE_FILE")
    return data


def save_state(ctx, path, home):
    """Keep the private landing URL with the login state, outside the task config."""
    if path.exists():
        read_state(path)
    data = ctx.storage_state()
    data["mail_home"] = trusted_url(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        pending.write_text(json.dumps(data), encoding="utf-8")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


@contextmanager
def browser(cfg, *, visible=False):
    from playwright.sync_api import sync_playwright

    raw = os.environ.get("MAIL_PROXY") or cfg.get("proxy")
    proxy = None
    if raw:
        proxy = (
            raw if isinstance(raw, dict) else {"server": raw if "://" in raw else "http://" + raw}
        )
    with sync_playwright() as pw:
        instance = pw.chromium.launch(
            channel="chromium", headless=not visible, chromium_sandbox=True, proxy=proxy
        )
        try:
            yield instance
        finally:
            instance.close()


def open_home(ctx, url):
    pg = ctx.new_page()
    pg.goto(trusted_url(url), wait_until="domcontentloaded", timeout=40000)
    trusted_url(pg.url)
    if "login" in urlsplit(pg.url).path or "session_timeout" in pg.url:
        raise MailError("LOGIN_EXPIRED")
    pg.locator("#folder_4").wait_for(state="visible", timeout=20000)
    trusted_url(pg.url)
    return pg


@contextmanager
def mailbox(cfg):
    data = read_state(state_path(cfg))
    home = trusted_url(data.get("mail_home") or cfg.get("home_url") or HOME)
    with browser(cfg) as instance:
        state = {k: data[k] for k in ("cookies", "origins")}
        ctx = instance.new_context(storage_state=state, viewport={"width": 1280, "height": 900})
        try:
            yield ctx, home
        finally:
            ctx.close()


def error_message(exc):
    # Browser exceptions can include the session URL or page contents.
    if isinstance(exc, MailError):
        return str(exc)
    if isinstance(exc, ModuleNotFoundError):
        return "PLAYWRIGHT_REQUIRED"
    return f"{type(exc).__name__} 请检查配置、登录状态、浏览器及页面控件。"
